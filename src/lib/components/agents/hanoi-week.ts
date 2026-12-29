export const weatherKeys = [
	'temperature_2m',
	'relative_humidity_2m',
	'precipitation',
	'wind_speed_10m'
];
export const airKeys = ['pm2_5', 'pm10', 'us_aqi'];
export type Series = {
	latitude: number;
	longitude: number;
	utc_offset_seconds: number;
	hourly: { time: string[] } & Record<string, number[]>;
};
const sum = (v: number[]) => v.reduce((a, b) => a + b, 0);
const mean = (v: number[]) => sum(v) / v.length;
export const fmt = (v: number) => v.toFixed(1).replace('.', ',');
export function summarize(w: Series, a: Series, now: number) {
	const times = Array.from({ length: 168 }, (_, i) =>
		new Date(Math.floor((now + 7 * 3600000) / 86400000) * 86400000 + (i - 168) * 3600000)
			.toISOString()
			.slice(0, 16)
	);
	for (const [data, keys] of [
		[w, weatherKeys],
		[a, airKeys]
	] as const) {
		if (
			data?.utc_offset_seconds !== 25200 ||
			times.some(
				(t, i) =>
					data.hourly?.time?.[i] !== t || keys.some((k) => !Number.isFinite(data.hourly[k]?.[i]))
			)
		)
			throw Error('Không đủ 168 giờ đồng bộ tại Hà Nội. Hãy thử lại sau.');
	}
	function stats(i: number, n: number) {
		const get = (k: string): number[] =>
			(weatherKeys.includes(k) ? w : a).hourly[k].slice(i, i + n);
		const temp = get('temperature_2m'),
			aqi = get('us_aqi');
		return {
			day: times[i].slice(0, 10),
			low: Math.min(...temp),
			high: Math.max(...temp),
			temp: mean(temp),
			humidity: mean(get('relative_humidity_2m')),
			rain: sum(get('precipitation')),
			wind: mean(get('wind_speed_10m')),
			pm: mean(get('pm2_5')),
			pm10: mean(get('pm10')),
			aqi: Math.max(...aqi),
			peak: times[i + aqi.indexOf(Math.max(...aqi))],
			bad: aqi.filter((x) => x > 150).length
		};
	}
	const days = Array.from({ length: 7 }, (_, i) => stats(i * 24, 24)),
		week = stats(0, 168);
	const byPM = [...days].sort((x, y) => x.pm - y.pm),
		byTemp = [...days].sort((x, y) => x.temp - y.temp);
	const date = (d: string) => d.slice(8, 10) + '/' + d.slice(5, 7);
	const facts = {
		A:
			'PM2.5 trung bình ngày cao nhất vào ' +
			date(byPM[6].day) +
			' (' +
			fmt(byPM[6].pm) +
			' µg/m³), thấp nhất vào ' +
			date(byPM[0].day) +
			' (' +
			fmt(byPM[0].pm) +
			' µg/m³).',
		B:
			'Có ' +
			week.bad +
			' trong 168 giờ có US AQI trên 150. Đỉnh ' +
			week.aqi +
			' xuất hiện lúc ' +
			week.peak.slice(11) +
			' ngày ' +
			date(week.peak) +
			'.',
		C:
			'Nhiệt độ trung bình ngày dao động từ ' +
			fmt(byTemp[0].temp) +
			' °C ngày ' +
			date(byTemp[0].day) +
			' đến ' +
			fmt(byTemp[6].temp) +
			' °C ngày ' +
			date(byTemp[6].day) +
			'.',
		D:
			'Có ' +
			days.filter((d) => d.rain > 0).length +
			' ngày có mưa, tổng lượng mưa ' +
			fmt(week.rain) +
			' mm. Độ ẩm trung bình ' +
			fmt(week.humidity) +
			'%.'
	};
	return {
		days,
		week,
		facts,
		grids: [w, a].map((x) => [x.latitude, x.longitude]),
		fetched: new Date(now).toISOString()
	};
}

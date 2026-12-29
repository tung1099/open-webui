import { fmt, type summarize } from './hanoi-week';
export function trends({ days, week }: ReturnType<typeof summarize>) {
	const first = days[0],
		last = days[6];
	const diff = (v: number, unit: string) =>
		Math.abs(v) < 0.05
			? 'gần như không đổi'
			: (v > 0 ? 'tăng ' : 'giảm ') + fmt(Math.abs(v)) + ' ' + unit;
	const pm = last.pm - first.pm,
		temp = last.temp - first.temp;
	const comparison =
		'So với ngày đầu, ngày cuối có PM2.5 ' +
		diff(pm, 'µg/m³') +
		' và nhiệt độ trung bình ' +
		diff(temp, '°C') +
		'.';
	const exposure =
		'US AQI trên 150 trong ' +
		week.bad +
		'/168 giờ (' +
		fmt((week.bad * 100) / 168) +
		'%), trải trên ' +
		days.filter((d) => d.bad > 0).length +
		' ngày.';
	return {
		comparison,
		exposure,
		pmChange: pm,
		tempChange: temp,
		chart: days.map((d) => ({ day: d.day, pm: d.pm, temp: d.temp, aqi: d.aqi }))
	};
}

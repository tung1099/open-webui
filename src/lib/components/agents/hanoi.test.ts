import { test, expect } from 'vitest';
import { evaluate, summarize, type Series } from './hanoi';
const now = Date.UTC(2026, 11, 29, 3);
const time = Array.from({ length: 168 }, (_, i) =>
	new Date(Date.UTC(2026, 11, 22, i)).toISOString().slice(0, 16)
);
const series = () =>
	({
		latitude: 21,
		longitude: 106,
		utc_offset_seconds: 25200,
		hourly: {
			time,
			...Object.fromEntries(
				[
					'temperature_2m',
					'relative_humidity_2m',
					'precipitation',
					'wind_speed_10m',
					'pm2_5',
					'pm10',
					'us_aqi'
				].map((k) => [k, Array(168).fill(1)])
			)
		}
	}) as unknown as Series;
test('Hanoi uses full local days, threshold and daily totals', () => {
	const a = series();
	a.hourly.us_aqi[2] = 150;
	a.hourly.us_aqi[167] = 165;
	const data = summarize(series(), a, now);
	expect(data.week).toMatchObject({ peak: '2026-12-28T23:00', bad: 1, rain: 168 });
	expect(data.days[0].rain).toBe(24);
	expect(evaluate(data, '{"air":"B","weather":"D"}')).toContain('165');
	expect(() => evaluate(data, '{"air":"B","weather":"A"}')).toThrow();
});
test('missing hours and null readings stop reporting', () => {
	const a = series();
	a.hourly.pm10[3] = NaN;
	expect(() => summarize(series(), a, now)).toThrow();
	const b = series();
	b.hourly.time = b.hourly.time.slice(1);
	expect(() => summarize(b, series(), now)).toThrow();
});

import { trends } from './trends';
test('trend comparison distinguishes first and last day and counts affected days', () => {
	const a = series(),
		w = series();
	a.hourly.us_aqi[0] = 151;
	a.hourly.us_aqi[1] = 151;
	a.hourly.pm2_5.fill(9, 144);
	w.hourly.temperature_2m.fill(-1, 144);
	const result = trends(summarize(w, a, now));
	expect(result.pmChange).toBe(8);
	expect(result.tempChange).toBe(-2);
	expect(result.chart).toHaveLength(7);
	expect(result.exposure).toContain('trên 1 ngày');
});

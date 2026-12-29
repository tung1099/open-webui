import { weatherKeys, airKeys, fmt, summarize } from './hanoi-week';
export { summarize, type Series } from './hanoi-week';
import type { Step, Turn } from './workflow';
export const hanoiId = 'hanoi-environment';
export const question =
	'Thống kê và đánh giá thời tiết, chất lượng không khí tại Hà Nội trong 7 ngày trọn vẹn vừa qua. Xuất báo cáo.';
export const instructions =
	'Bạn là biên tập viên môi trường. Đọc số liệu và các nhận định đã kiểm chứng. Chọn một nhận định về không khí và một về thời tiết đáng chú ý nhất theo yêu cầu. Chỉ trả về JSON {"air":"A hoặc B","weather":"C hoặc D"} với mỗi giá trị là một chữ cái.';
export function hanoiSteps(model?: string): Step[] {
	return [
		{ kind: 'input', label: 'Hà Nội · 7 ngày' },
		{ kind: 'tool', label: 'Thời tiết', source: 'weather' },
		{ kind: 'tool', label: 'Không khí', source: 'air' },
		{ kind: 'skill', label: 'Thống kê', skill: 'hanoi-week' },
		{ kind: 'skill', label: 'Xu hướng & biểu đồ', skill: 'hanoi-trends' },
		{ kind: 'ai', label: 'Đánh giá', model, prompt: instructions },
		{ kind: 'output', label: 'Xuất báo cáo' }
	];
}
type Source = 'weather' | 'air';
export function sourceUrl(source: Source) {
	const base =
		source === 'weather'
			? 'api.open-meteo.com/v1/forecast'
			: 'air-quality-api.open-meteo.com/v1/air-quality';
	return (
		'https://' +
		base +
		'?latitude=21.0285&longitude=105.8542&hourly=' +
		(source === 'weather' ? weatherKeys : airKeys).join(',') +
		'&past_days=7&forecast_days=1&timezone=Asia%2FBangkok'
	);
}
type Summary = ReturnType<typeof summarize>;
export function evaluate(data: Summary, response: string) {
	const match = response.match(/\{[^{}]+\}/);
	if (!match) throw Error('Model chưa trả về JSON đánh giá. Hãy chạy lại hoặc đổi model.');
	const { air, weather } = JSON.parse(match[0]);
	if (!['A', 'B'].includes(air) || !['C', 'D'].includes(weather))
		throw Error('Model trả về lựa chọn không hợp lệ.');
	return [
		air === 'A' ? data.facts.A : data.facts.B,
		weather === 'C' ? data.facts.C : data.facts.D
	].join('\n');
}
const escapeHTML = (v: unknown) =>
	String(v)
		.replaceAll('&', '&amp;')
		.replaceAll('<', '&lt;')
		.replaceAll('>', '&gt;')
		.replaceAll('"', '&quot;');
export function reportData(t: Turn) {
	const data =
		t.trace.find((e) => e.config?.skill === 'hanoi-week')?.output ??
		t.trace.find((e) => e.kind === 'skill')?.output;
	if (!data) throw Error('Thiếu dữ liệu thống kê.');
	return data as Summary;
}
export function reportHTML(t: Turn) {
	const data = reportData(t);
	const model = (t.trace.find((e) => e.kind === 'ai')?.input as { model: string }).model;
	const { days, week, facts, grids } = data;
	const category =
		week.aqi <= 50
			? 'Tốt'
			: week.aqi <= 100
				? 'Trung bình'
				: week.aqi <= 150
					? 'Không tốt cho nhóm nhạy cảm'
					: week.aqi <= 200
						? 'Không tốt cho sức khỏe'
						: week.aqi <= 300
							? 'Rất không tốt cho sức khỏe'
							: 'Nguy hại';
	const rows = [...days, week]
		.map(
			(d, i) =>
				`<tr><th>${i === 7 ? 'Cả tuần' : d.day.slice(5).split('-').reverse().join('/')}</th><td>${fmt(d.low)}–${fmt(d.high)}</td>${[d.temp, d.humidity, d.rain, d.wind, d.pm, d.pm10].map((v) => '<td>' + fmt(v) + '</td>').join('')}<td class="${d.aqi > 150 ? 'alert' : ''}">${d.aqi}</td><td>${d.bad}</td></tr>`
		)
		.join('');
	const bars = days
		.map(
			(d) =>
				`<div class="bar"><span>${d.day.slice(5).split('-').reverse().join('/')}</span><i style="width:${(70 * d.pm) / Math.max(1, ...days.map((x) => x.pm))}%"></i>${fmt(d.pm)}</div>`
		)
		.join('');
	return `<!doctype html><html lang="vi"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Hà Nội · Báo cáo môi trường</title>
<style>body{font:15px/1.55 system-ui;color:#153246;margin:3% auto;padding:0 3%;max-width:1050px}h1{font-size:clamp(24px,4vw,36px);line-height:1.2;margin:10px 0}h2{font-size:18px;margin:20px 0 8px}b,a{color:#067569}section{display:flex;gap:12px;flex-wrap:wrap;margin:16px 0}article{background:#ecf6f5;border-radius:12px;padding:14px;flex:1;min-width:125px}strong{display:block;font-size:22px}table{border-collapse:collapse;min-width:760px;width:100%;font-size:13px}td,th{text-align:right;border-bottom:1px solid #dae4e7;padding:7px}th:first-child{text-align:left}tbody tr:last-child{background:#ecf6f5;font-weight:bold}.alert{color:#ad3526}.bar{display:flex;gap:12px;align-items:center;font-size:13px}.bar i{background:#12897e;border-radius:3px;height:10px}footer{font-size:12px;color:#49616e;border-top:1px solid #ccc;margin-top:15px;padding-top:10px}p{margin:6px 0}@media print{body{font-size:12px;margin:0;padding:0;print-color-adjust:exact}table{min-width:0;font-size:10px}td,th{padding:4px}h1{font-size:24px}h2{margin-top:10px}article{padding:8px;min-width:0}strong{font-size:16px}}</style>
<b>HÀ NỘI　 /　${days[0].day} – ${days[6].day}　 ·　 UTC+7</b><h1>Thời tiết và chất lượng không khí</h1>
<p>168 giờ dữ liệu mô hình tại khu vực trung tâm. Các giá trị không đại diện cho từng trạm hoặc toàn thành phố.</p>
<section><article>Nhiệt độ TB<strong>${fmt(week.temp)} °C</strong></article><article>PM2.5 TB<strong>${fmt(week.pm)} µg/m³</strong></article><article>US AQI cao nhất<strong>${week.aqi}</strong></article><article>US AQI trên 150<strong>${week.bad} giờ</strong></article></section>
<h2>Điểm nổi bật</h2><p>Đỉnh US AQI thuộc mức <b>${category}</b> theo <a href="https://www.airnow.gov/aqi/aqi-basics/">thang AirNow</a>. Các giờ trên 150 chiếm ${fmt((week.bad * 100) / 168)}% thời gian trong tuần.</p>${t.answer
		.split('\n')
		.map((x) => '<p>' + escapeHTML(x) + '</p>')
		.join('')}
<h2>PM2.5 trung bình theo ngày · µg/m³</h2>${bars}
<h2>US AQI cao nhất theo ngày</h2>${days.map((d) => `<div class="bar"><span>${d.day.slice(5).split('-').reverse().join('/')}</span><i style="background:${d.aqi > 150 ? '#ad3526' : '#3475aa'};width:${(70 * d.aqi) / Math.max(1, week.aqi)}%"></i>${d.aqi}</div>`).join('')}
<h2>Thống kê từng ngày</h2><div style="overflow:auto"><table><thead><tr><th>Ngày</th><th>Min–max<br>°C</th><th>TB<br>°C</th><th>Ẩm<br>%</th><th>Mưa<br>mm</th><th>Gió<br>km/h</th><th>PM2.5<br>µg/m³</th><th>PM10<br>µg/m³</th><th>US AQI<br>đỉnh</th><th>Giờ<br>&gt;150</th></tr></thead><tbody>${rows}</tbody></table></div>
<p>${Object.values(facts)
		.filter((x) => !t.answer.includes(x))
		.join(' ')}</p>
<footer>Trung bình cộng các giờ cho nhiệt độ, độ ẩm, gió 10 m và bụi. Mưa cộng dồn. US AQI là chỉ số theo giờ của Mỹ, khác VN_AQI. Giá trị trên 150 được tô đỏ. Các ô lưới thời tiết và không khí lần lượt là ${escapeHTML(grids.map((g) => g.join(', ')).join(' và '))}.<br>
Nguồn <a href="https://open-meteo.com/en/docs">Open-Meteo Weather</a> · <a href="https://open-meteo.com/en/docs/air-quality-api">CAMS / Open-Meteo Air Quality</a> · <a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>. Tổng hợp lúc ${new Date(data.fetched).toLocaleString('vi-VN', { timeZone: 'Asia/Ho_Chi_Minh' })}. Model chọn nhận định: ${escapeHTML(model)}.</footer></html>`;
}

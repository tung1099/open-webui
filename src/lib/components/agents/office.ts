import { reportData } from './hanoi';
import { fmt } from './hanoi-week';
import type { Turn } from './workflow';

export type OfficeFormat = 'docx' | 'xlsx' | 'pptx';
export async function officeFile(turn: Turn, format: OfficeFormat): Promise<Blob> {
	const { days, week, facts } = reportData(turn);
	const title = 'Hà Nội · Thời tiết và chất lượng không khí';
	const period = days[0].day + ' – ' + days[6].day + '   /   UTC+7';
	const source =
		'Nguồn: Open-Meteo Weather và CAMS / Open-Meteo Air Quality (CC BY 4.0). Dữ liệu mô hình tại khu vực trung tâm Hà Nội, không phải quan trắc toàn thành phố.';
	const notes = [
		...turn.answer.split('\n'),
		...Object.values(facts).filter((f) => !turn.answer.includes(f))
	];
	const rows = [...days, week].map((d, i) => [
		i === 7 ? 'Cả tuần' : d.day,
		d.temp,
		d.pm,
		d.pm10,
		d.rain,
		d.aqi,
		d.bad
	]);
	const headers = ['Ngày', 'TB °C', 'PM2.5', 'PM10', 'Mưa mm', 'AQI đỉnh', 'Giờ >150'];
	const units =
		'PM2.5 và PM10 tính theo µg/m³. AQI theo thang Mỹ. Nhiệt độ và bụi lấy trung bình theo giờ, lượng mưa cộng dồn.';
	if (format === 'xlsx') {
		const X = await import('xlsx');
		const book = X.utils.book_new();
		function sheet(name: string, values: (string | number)[][], widths: number[]) {
			const s = X.utils.aoa_to_sheet(values);
			s['!cols'] = widths.map((wch) => ({ wch }));
			X.utils.book_append_sheet(book, s, name);
		}
		sheet(
			'Theo ngày',
			[
				[...headers, 'Độ ẩm %', 'Gió km/h', 'Thấp °C', 'Cao °C', 'Giờ đỉnh AQI'],
				...rows.map((r, i) => {
					const d = days[i] ?? week;
					return [
						...r.map((v) => (typeof v === 'number' ? Number(v.toFixed(2)) : v)),
						Number(d.humidity.toFixed(1)),
						Number(d.wind.toFixed(1)),
						d.low,
						d.high,
						d.peak
					];
				})
			],
			[16, 12, 12, 12, 12, 12, 12, 12, 12, 12, 12, 22]
		);
		type Raw = { hourly: Record<string, (string | number)[]> };
		const raw = turn.trace
			.filter((t) => t.kind === 'tool' && t.raw)
			.map((t) => (t.raw as Raw).hourly);
		if (raw.length === 2) {
			const [w, a] = raw;
			sheet(
				'Theo giờ',
				[
					['Giờ UTC+7', 'Nhiệt độ °C', 'Độ ẩm %', 'Mưa mm', 'Gió km/h', 'PM2.5', 'PM10', 'US AQI'],
					...w.time
						.slice(0, 168)
						.map((t, i) => [
							t,
							w.temperature_2m[i],
							w.relative_humidity_2m[i],
							w.precipitation[i],
							w.wind_speed_10m[i],
							a.pm2_5[i],
							a.pm10[i],
							a.us_aqi[i]
						])
				],
				[22, 15, 14, 14, 14, 12, 12, 12]
			);
		}
		sheet(
			'Nhận định',
			[title, period, ...notes, units, source].map((x) => [x]),
			[165]
		);
		return new Blob([X.write(book, { type: 'array', bookType: 'xlsx' })], {
			type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
		});
	}
	if (format === 'docx') {
		const { Document, Packer, Paragraph, TextRun, Table, TableRow, TableCell, WidthType } =
			await import('docx');
		const para = (text: string, size = 21, color = '213849', bold = false) =>
			new Paragraph({
				spacing: { after: 115 },
				children: [new TextRun({ text, size, color, bold, font: 'Arial' })]
			});
		const table = new Table({
			width: { size: 100, type: WidthType.PERCENTAGE },
			rows: [headers, ...rows].map(
				(row, i) =>
					new TableRow({
						tableHeader: i === 0,
						children: row.map(
							(v) =>
								new TableCell({
									shading: { fill: i === 0 ? '075E60' : i % 2 ? 'ECF6F5' : 'FFFFFF' },
									margins: { top: 60, left: 70, right: 60, bottom: 10 },
									children: [
										para(
											typeof v === 'number' && !Number.isInteger(v) ? fmt(v) : String(v),
											17,
											i ? '153246' : 'FFFFFF',
											i === 0 || i === 8
										)
									]
								})
						)
					})
			)
		});
		return Packer.toBlob(
			new Document({
				sections: [
					{
						properties: { page: { margin: { top: 850, bottom: 850, left: 900, right: 900 } } },
						children: [
							para(period, 20, '037470', true),
							para(title, 34, '153246', true),
							para('Điểm nổi bật', 25, '037470', true),
							...notes.map((x) => para(x)),
							para('Thống kê theo ngày', 25, '037470', true),
							table,
							para(''),
							para(units, 18),
							para(source, 18)
						]
					}
				]
			})
		);
	}
	const { default: Pptx } = await import('pptxgenjs');
	const deck = new Pptx();
	deck.layout = 'LAYOUT_WIDE';
	deck.title = title;
	function page(heading: string) {
		const slide = deck.addSlide();
		slide.addText(period, {
			x: 0.65,
			y: 0.35,
			w: 12,
			h: 0.35,
			fontSize: 14,
			bold: true,
			color: '07746C'
		});
		slide.addText(heading, {
			x: 0.65,
			y: 0.85,
			w: 12,
			h: 0.65,
			fontSize: 28,
			bold: true,
			color: '153246'
		});
		slide.addText(source, { x: 0.65, y: 6.8, w: 12, h: 0.4, fontSize: 10, color: '52687A' });
		return slide;
	}
	const intro = page(title);
	intro.addText(
		fmt(week.temp) +
			' °C trung bình     /     ' +
			fmt(week.pm) +
			' µg/m³ PM2.5     /     ' +
			week.aqi +
			' US AQI đỉnh',
		{ x: 0.7, y: 1.9, w: 12, h: 0.65, bold: true, fontSize: 21, color: '07746C' }
	);
	intro.addText(turn.answer, {
		x: 0.7,
		y: 2.8,
		w: 11.8,
		h: 3.5,
		fontSize: 18,
		paraSpaceAfter: 12,
		valign: 'top',
		color: '153246',
		fit: 'shrink'
	});
	for (const [key, heading, fact] of [
		['pm', 'PM2.5 trung bình ngày (µg/m³)', facts.A],
		['temp', 'Nhiệt độ trung bình ngày (°C)', facts.C],
		['aqi', 'US AQI cao nhất theo ngày', facts.B]
	] as const) {
		const slide = page(heading);
		slide.addChart(
			deck.ChartType.bar,
			[
				{
					name: heading,
					labels: days.map((d) => d.day.slice(5).split('-').reverse().join('/')),
					values: days.map((d) => Number(d[key].toFixed(1)))
				}
			],
			{
				x: 0.7,
				y: 1.8,
				w: 11.8,
				h: 4,
				barDir: 'col',
				showValue: true,
				dataLabelFormatCode: key === 'aqi' ? '0' : '0.0',
				chartColors: [key === 'aqi' ? 'AC522F' : '087B74'],
				showLegend: false
			}
		);
		slide.addText(fact, { x: 0.7, y: 5.9, w: 11.8, h: 0.65, fontSize: 16, color: '153246' });
	}
	return (await deck.write({ outputType: 'blob' })) as Blob;
}

import { layout, type CVStyle, type CVLine } from './resume';

const navy = '132D46',
	teal = '006960',
	slate = '465F71',
	ink = '213649',
	mist = 'EDF5F4';
export async function resumeFile(value: string, format: 'docx' | 'pdf', style: CVStyle = 'modern') {
	const { head, main, side } = layout(value, style);
	const modern = style === 'modern';
	if (format === 'docx') {
		const {
			Document,
			Paragraph,
			TextRun,
			Packer,
			HeadingLevel,
			Table,
			TableRow,
			TableCell,
			BorderStyle,
			WidthType,
			TableLayoutType
		} = await import('docx');
		const para = (l: CVLine) =>
			new Paragraph({
				heading: l.title
					? HeadingLevel.TITLE
					: l.heading
						? HeadingLevel.HEADING_1
						: l.sub
							? HeadingLevel.HEADING_2
							: undefined,
				keepNext: l.title || l.heading || l.sub || l.meta,
				widowControl: true,
				bullet: l.bullet ? { level: 0 } : undefined,
				spacing: {
					before: l.title ? 130 : l.heading ? 140 : l.sub ? 70 : 0,
					after: l.heading ? 90 : modern ? 80 : 55,
					line: l.title ? 300 : modern ? 275 : 253
				},
				children: [
					new TextRun({
						text: l.heading ? l.text.toUpperCase() : l.text,
						font: 'Arial',
						size: l.title ? 52 : l.role ? 27 : l.heading ? 22 : l.sub ? 22 : l.meta ? 18 : 20,
						bold: l.title || l.heading || l.sub,
						characterSpacing: l.heading ? 21 : 0,
						color:
							modern && (l.title || l.role)
								? 'FFFFFF'
								: l.heading
									? teal
									: l.title || l.sub
										? navy
										: l.meta
											? slate
											: ink
					})
				]
			});
		const edge = { style: BorderStyle.NONE, size: 0, color: 'FFFFFF' };
		function row(cells: { width: number; lines: CVLine[]; fill: string }[]) {
			return new Table({
				width: { size: 10400, type: WidthType.DXA },
				columnWidths: cells.map((c) => c.width),
				layout: TableLayoutType.FIXED,
				borders: {
					top: edge,
					bottom: edge,
					left: edge,
					right: edge,
					insideVertical: edge,
					insideHorizontal: edge
				},
				rows: [
					new TableRow({
						children: cells.map(
							(c) =>
								new TableCell({
									width: { size: c.width, type: WidthType.DXA },
									shading: { fill: c.fill },
									margins: { top: 250, bottom: 240, left: 300, right: 265 },
									children: c.lines.map(para)
								})
						)
					})
				]
			});
		}
		const children = modern
			? [
					row([{ width: 10400, lines: head, fill: navy }]),
					new Paragraph({ spacing: { before: 0, after: 0, line: 60 } }),
					...(side.length
						? [
								row([
									{ width: 3300, lines: side, fill: mist },
									{ width: 7100, lines: main, fill: 'FFFFFF' }
								])
							]
						: main.map(para))
				]
			: [...head, ...main].map(para);
		return Packer.toBlob(
			new Document({
				sections: [
					{
						properties: {
							page: {
								size: { width: 11906, height: 16838 },
								margin: { top: 720, bottom: 720, left: 753, right: 753 }
							}
						},
						children
					}
				]
			})
		);
	}
	const { jsPDF } = await import('jspdf');
	const response = await fetch('/assets/fonts/Inter-Variable.ttf');
	if (!response.ok) throw Error('Không tải được phông chữ tiếng Việt.');
	const bytes = new Uint8Array(await response.arrayBuffer());
	let raw = '';
	for (let i = 0; i < bytes.length; i += 8192)
		raw += String.fromCharCode(...bytes.subarray(i, i + 8192));
	const pdf = new jsPDF({ unit: 'pt', format: 'a4', compress: true });
	pdf.addFileToVFS('Inter.ttf', btoa(raw));
	pdf.addFont('Inter.ttf', 'Inter', 'normal');
	pdf.setFont('Inter', 'normal');
	const width = pdf.internal.pageSize.getWidth(),
		height = pdf.internal.pageSize.getHeight();
	const split = side.length > 0;
	function text(x: number, y: number, s: string, size: number, color: string, bold = false) {
		pdf
			.setFontSize(size)
			.setTextColor('#' + color)
			.setDrawColor('#' + color)
			.setLineWidth(size * 0.023);
		pdf.text(s, x, y, { renderingMode: bold ? 'fillThenStroke' : 'fill' });
	}
	const name = head[0].text,
		role = head[1]?.text ?? '';
	const headerWidth = width - (modern ? 168 : 90);
	const nameRows = pdf.setFontSize(28).splitTextToSize(name, headerWidth) as string[];
	const roleRows = role ? (pdf.setFontSize(13).splitTextToSize(role, headerWidth) as string[]) : [];
	const top = (modern ? 57 : 35) + nameRows.length * 32 + roleRows.length * 18;
	function page(first: boolean) {
		const h = first ? top : 53;
		if (modern) pdf.setFillColor('#' + navy).rect(0, 0, width, h, 'F');
		if (split) pdf.setFillColor('#' + mist).rect(0, h, 182, height - h, 'F');
		if (first) {
			if (modern) {
				const initials = name
					.split(/\s+/)
					.filter((_, i, a) => i === 0 || i === a.length - 1)
					.map((s) => s[0])
					.join('')
					.toUpperCase();
				pdf.setFillColor('#22605F').circle(65, top / 2, 31, 'F');
				pdf
					.setDrawColor('#78D5BD')
					.setLineWidth(1)
					.circle(65, top / 2, 31, 'S');
				pdf.setFontSize(20);
				text(65 - pdf.getTextWidth(initials) / 2, top / 2 + 7, initials, 20, 'FFFFFF', true);
			}
			const x = modern ? 118 : 45;
			nameRows.forEach((r, i) =>
				text(x, (modern ? 49 : 38) + i * 32, r, 28, modern ? 'FFFFFF' : navy, true)
			);
			roleRows.forEach((r, i) =>
				text(
					x,
					(modern ? 49 : 38) + (nameRows.length - 1) * 32 + 25 + i * 18,
					r,
					13,
					modern ? '9BE2D5' : teal
				)
			);
		} else text(32, 32, nameRows[0], 13, modern ? 'FFFFFF' : navy, true);
		if (!modern)
			pdf
				.setDrawColor('#' + teal)
				.setLineWidth(1)
				.line(45, h - 4, width - 45, h - 4);
	}
	page(true);
	function column(lines: CVLine[], x: number, w: number, narrow: boolean) {
		let y = top + (modern ? 16 : 6),
			p = 1;
		pdf.setPage(p);
		for (const [index, l] of lines.entries()) {
			const size = l.heading ? 11 : l.sub ? (narrow ? 10 : 11) : l.meta ? 9.2 : narrow ? 9.8 : 10.3;
			const indent = l.bullet ? 12 : 0;
			pdf.setFontSize(size);
			const rows = pdf.splitTextToSize(
				l.heading ? l.text.toUpperCase() : l.text,
				w - indent
			) as string[];
			const lead = size * (modern ? 1.4 : 1.31);
			const gap = index === 0 ? 0 : l.heading ? (modern ? 12 : 7) : l.sub ? 4 : 0;
			const reserve = l.heading ? 46 : l.sub ? 32 : l.meta ? 17 : 0;
			if (y + gap + lead * rows.length + reserve > height - 32 && rows.length * lead < height - 175)
				next();
			else y += gap;
			for (const [j, r] of rows.entries()) {
				if (y + lead > height - 32) next();
				if (j === 0 && l.bullet)
					pdf.setFillColor('#' + teal).circle(x + 3, y + size - 3, 1.65, 'F');
				text(
					x + indent,
					y + size,
					r,
					size,
					l.heading ? teal : l.sub ? navy : l.meta ? slate : ink,
					l.heading || l.sub
				);
				y += lead;
			}
			if (l.heading) {
				pdf
					.setDrawColor('#ABCCC8')
					.setLineWidth(0.6)
					.line(x, y + 2, x + w, y + 2);
				y += modern ? 9 : 6;
			} else y += l.sub ? 3 : modern ? 5 : 3;
		}
		function next() {
			if (++p > pdf.getNumberOfPages()) {
				pdf.addPage();
				page(false);
			} else pdf.setPage(p);
			y = 72;
		}
	}
	column(main, split ? 207 : 45, width - (split ? 237 : 90), false);
	if (split) column(side, 24, 137, true);
	return pdf.output('blob');
}

import type { Step, Turn } from './workflow';

export function isCVSkill(data: Step) {
	return (
		data.kind === 'skill' &&
		(data.skill === 'xfyun-resume' || data.label.toLowerCase() === 'xfyun-resume')
	);
}
export function isResume(turn: Turn) {
	return (
		turn.workflow?.nodes.some((n) => isCVSkill(n.data)) ||
		turn.trace.some((t) => t.config && isCVSkill(t.config))
	);
}
export const cvInstruction = `Viết ngay bản nháp CV tiếng Việt để xuất Word và PDF. Chỉ dùng dữ liệu ứng viên trong hội thoại. Bỏ mục thiếu thông tin. Không thêm công ty, thời gian, nhiệm vụ, công nghệ, số liệu hay kết quả không được cung cấp. Không hỏi thêm, không gọi công cụ, không thêm lời dẫn.
Trình bày theo từng dòng Markdown, không dùng bảng hoặc khối mã:
# Họ tên
Vị trí ứng tuyển
## Liên hệ
Mỗi dòng một kênh liên hệ hoặc địa điểm.
## Hồ sơ
Viết 2–3 câu nêu kinh nghiệm, loại sản phẩm và thế mạnh gắn với yêu cầu vị trí. Tránh tính từ sáo rỗng.
## Kinh nghiệm
### Chức danh — Công ty
> Thời gian
Mỗi vai trò có 2–4 gạch đầu dòng nếu đủ dữ kiện. Bắt đầu bằng động từ. Nêu việc đã làm, cách làm và tác động. Gắn công nghệ vào công việc cụ thể. Đặt số liệu trong bối cảnh, giữ đúng đơn vị và phạm vi thử nghiệm.
## Dự án tiêu biểu
### Tên dự án
> Công nghệ sử dụng
Mô tả vấn đề của người dùng, trách nhiệm của ứng viên, quyết định kỹ thuật, cách kiểm chứng và kết quả khi có bằng chứng. Không lặp lại phần kinh nghiệm.
## Kỹ năng
Dùng ### cho từng nhóm, sau đó liệt kê các công nghệ liên quan.
## Học vấn
## Chứng chỉ
## Ngoại ngữ
Chỉ giữ những mục có nội dung. Dùng "- " cho từng gạch đầu dòng. Nếu người dùng bổ sung thông tin, viết lại toàn bộ CV.`;
export function draft(answer: string) {
	const known = answer.split(/thông tin đã có\s*:?/i)[1]?.split(/thông tin cần bổ sung/i)[0];
	if (known && /thông tin cần bổ sung/i.test(answer)) {
		const lines = known
			.split('\n')
			.map((line) =>
				line
					.replace(/\*\*/g, '')
					.replace(/^\s*[-•]\s*/, '')
					.trim()
			)
			.filter(Boolean);
		const field = (key: string) =>
			lines
				.find((l) => l.toLowerCase().startsWith(key + ':'))
				?.split(':')
				.slice(1)
				.join(':')
				.trim();
		const name = field('họ tên');
		if (name)
			return [
				'# ' + name,
				field('vị trí'),
				...lines
					.filter((l) => !/^(họ tên|vị trí):/i.test(l))
					.map((l) => l.replace(/^([^:]+):\s*/, '## $1\n'))
			]
				.filter(Boolean)
				.join('\n\n');
	}
	if (
		/thông tin cần bổ sung|vui lòng (cung cấp|bổ sung)|hãy cung cấp thêm/i.test(answer) &&
		!/^# /m.test(answer)
	)
		return '';
	return answer.trim();
}
export type CVStyle = 'modern' | 'ats';
export function linesOf(value: string) {
	let inHeader = true,
		side = false;
	return value
		.normalize('NFC')
		.split(/\r?\n/)
		.map((s) => s.trim())
		.filter((s) => s && !/^(```.*|---+)$/.test(s))
		.map((s, i) => {
			const title = i === 0;
			const sub = !title && /^###\s/.test(s);
			const heading = !title && !sub && /^(#{1,2}\s|\*\*[^*]+\*\*$)/.test(s);
			const bullet = /^[-*•]\s/.test(s);
			const meta = /^>\s/.test(s);
			const text = s
				.replace(/^#{1,6}\s+|^[-*•>]\s+/, '')
				.replace(/\*\*|__|`/g, '')
				.replace(/\[([^\]]+)\]\([^)]+\)/g, '$1')
				.trim();
			if (heading || sub || bullet) inHeader = false;
			if (heading)
				side =
					/^(liên hệ|thông tin liên hệ|kỹ năng|kĩ năng|công nghệ|học vấn|đào tạo|chứng chỉ|ngoại ngữ|ngôn ngữ|contact|education|skills|languages)/i.test(
						text
					);
			return { text, title, heading, bullet, meta, sub, side, role: !title && i === 1 && inHeader };
		})
		.filter((l) => l.text);
}
export type CVLine = ReturnType<typeof linesOf>[number];
export const samplePrefix =
	'Soạn CV tiếng Việt cho hồ sơ giả lập sau. Dữ liệu này chỉ để thử giao diện.';
function compactATS(body: CVLine[]) {
	const content: CVLine[] = [],
		extra: CVLine[] = [],
		contact: CVLine[] = [];
	let group = content;
	for (const l of body) {
		if (l.heading)
			group = !l.side
				? content
				: /^(liên hệ|thông tin liên hệ|contact)/i.test(l.text)
					? contact
					: extra;
		if (l.side && !l.sub && !l.heading && !l.bullet && group.at(-1)?.sub) {
			const prev = group.pop()!;
			group.push({ ...l, sub: false, text: prev.text + ' — ' + l.text });
		} else group.push(l);
	}
	const contacts = contact.filter((l) => !l.heading);
	return [
		...(contacts.length
			? [{ ...contacts[0], text: contacts.map((l) => l.text).join('    /    '), meta: true }]
			: []),
		...content,
		...extra
	];
}
export function layout(value: string, style: CVStyle) {
	const lines = linesOf(value);
	if (!lines.length) throw Error('Chưa có nội dung CV.');
	const head = lines.filter((l) => l.title || l.role);
	const body = lines.filter((l) => !l.title && !l.role);
	const columns =
		style === 'modern' && body.some((l) => l.side) && body.some((l) => !l.side && l.heading);
	return {
		head,
		main: columns ? body.filter((l) => !l.side) : style === 'ats' ? compactATS(body) : body,
		side: columns ? body.filter((l) => l.side) : []
	};
}

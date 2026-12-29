import { test, expect } from 'vitest';
import { draft, linesOf } from './resume';
test('keeps supplied details and removes follow-up questions', () => {
	const s = draft(
		'**Thông tin đã có:**\n- Họ tên: Nguyễn An\n- Vị trí: Backend Developer\n- Kỹ năng: Java\n**Thông tin cần bổ sung:**\nEmail?'
	);
	expect(s).toBe('# Nguyễn An\n\nBackend Developer\n\n## Kỹ năng\nJava');
	expect(linesOf(s)[2].heading).toBe(true);
	expect(draft('Hãy cung cấp thêm thông tin')).toBe('');
});
import { layout } from './resume';
test('preserves contact, headings, contributions and dates in both layouts', () => {
	const cv =
		'# An\nDeveloper\n## Liên hệ\nan@example.com\n## Dự án\n### Order API\n> 2024\n- Chống trùng đơn';
	const m = layout(cv, 'modern');
	expect(m.side[1].text).toBe('an@example.com');
	expect(m.main.map((x) => x.text)).toEqual(['Dự án', 'Order API', '2024', 'Chống trùng đơn']);
	expect(m.main[1].sub).toBe(true);
	expect(m.main[2].meta).toBe(true);
	expect(layout(cv, 'ats').main.map((l) => l.text)).toEqual([
		'an@example.com',
		...m.main.map((l) => l.text)
	]);
	expect(layout('# An\nDeveloper\n## Kinh nghiệm\nJava', 'modern').side).toHaveLength(0);
});

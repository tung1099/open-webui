import { describe, expect, it } from 'vitest';
import { getMessageContentParts } from './index';

describe('getMessageContentParts', () => {
	it('does not read the number of a list item with the sentence before it', () => {
		const parts = getMessageContentParts(
			'Đây là báo cáo tuần của nhóm sản phẩm chúng ta.\n\n1. Hoàn thành luồng đăng nhập mới cho tất cả người dùng.\n2. Sửa xong lỗi hiển thị trên điện thoại di động.'
		);
		expect(parts).toEqual([
			'Đây là báo cáo tuần của nhóm sản phẩm chúng ta. Hoàn thành luồng đăng nhập mới cho tất cả người dùng.',
			'Sửa xong lỗi hiển thị trên điện thoại di động.'
		]);
	});

	it('pauses between short items without punctuation', () => {
		expect(getMessageContentParts('Việc cần làm:\n- Đăng nhập\n- Tìm kiếm')).toEqual([
			'Việc cần làm: Đăng nhập. Tìm kiếm'
		]);
	});
});

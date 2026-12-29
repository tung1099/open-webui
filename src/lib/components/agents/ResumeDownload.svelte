<script lang="ts">
	import { draft, layout, type CVStyle } from './resume';
	import { onDestroy } from 'svelte';
	export let answer: string;
	export let demo = false;
	const original = draft(answer);
	let value = original;
	let style: CVStyle = 'modern';
	let busy = false;
	let error = '';
	let dialog: HTMLDialogElement;
	let pages: HTMLDivElement;
	let disposed = false;
	onDestroy(() => {
		disposed = true;
	});
	$: summary = value.trim() ? layout(value, style) : null;
	$: needProject = !/^#{2,3}\s.*(dự án|project)/im.test(value);
	$: needContact = !/@|\+84|\b0\d{8,10}\b/.test(value);
	async function save(format: 'docx' | 'pdf' | 'preview') {
		busy = true;
		error = '';
		try {
			const { resumeFile } = await import('./resumeFiles');
			const blob = await resumeFile(value, format === 'preview' ? 'pdf' : format, style);
			if (format === 'preview') {
				const [pdfjs, worker] = await Promise.all([
					import('pdfjs-dist/legacy/build/pdf.mjs'),
					import('pdfjs-dist/legacy/build/pdf.worker.mjs?url')
				]);
				pdfjs.GlobalWorkerOptions.workerSrc = worker.default;
				const file = await pdfjs.getDocument({ data: await blob.arrayBuffer() }).promise;
				try {
					if (disposed) return;
					pages.replaceChildren();
					dialog.showModal();
					for (let i = 1; i <= file.numPages && dialog.open && !disposed; i++) {
						const page = await file.getPage(i);
						const viewport = page.getViewport({ scale: 1.7 });
						const canvas = document.createElement('canvas');
						canvas.width = viewport.width;
						canvas.height = viewport.height;
						canvas.setAttribute('aria-label', 'Trang ' + i);
						await page.render({ canvas, viewport }).promise;
						if (dialog.open && !disposed) pages.append(canvas);
					}
				} finally {
					await file.destroy();
				}
			} else {
				const url = URL.createObjectURL(blob);
				const a = document.createElement('a');
				a.href = url;
				a.download = style === 'modern' ? 'CV-Hien-dai.' + format : 'CV-ATS.' + format;
				a.click();
				setTimeout(() => URL.revokeObjectURL(url), 30000);
			}
		} catch (e) {
			error = String(e);
			dialog?.close();
		} finally {
			busy = false;
		}
	}
</script>

<section>
	<strong>Bản nháp CV</strong>
	{#if demo}<p>
			Hồ sơ minh họa. Tên công ty, chỉ số và dự án là dữ liệu giả lập. Mở cuộc mới để nhập hồ sơ
			thật.
		</p>{/if}
	{#if !original}<p>Chưa nhận được nội dung CV. Hãy bổ sung phần việc đã làm và kết quả cụ thể.</p>
	{:else if original !== answer.trim()}<p>
			Đã bỏ các câu hỏi bổ sung. Hãy kiểm tra phần thông tin còn lại.
		</p>{/if}
	<div class="options">
		{#each ['modern', 'ats'] as option}
			<button
				aria-pressed={style === option}
				disabled={busy}
				on:click={() => (style = option as CVStyle)}
			>
				<span
					class:split={option === 'modern' &&
						layout(value.trim() || 'CV', 'modern').side.length > 0}
					aria-hidden="true"
				></span>
				{option === 'modern' ? 'Hiện đại' : 'ATS một cột'}</button
			>
		{/each}
	</div>
	{#if summary}
		<div class="identity"><b>{summary.head[0].text}</b>{summary.head[1]?.text ?? ''}</div>
	{/if}
	<button class="preview" disabled={busy || !summary} on:click={() => save('preview')}
		>Xem trước PDF</button
	>
	<details open={!original || original !== answer.trim()}>
		<summary>Chỉnh sửa nội dung</summary>
		<small
			>Dùng # cho tên, ## cho mục, ### cho công ty hoặc dự án và dấu - cho từng công việc.</small
		>
		<textarea aria-label="Nội dung xuất CV" rows="13" bind:value disabled={busy}></textarea>
		<small>Chỉnh sửa chỉ áp dụng cho bản xem trước và tệp tải xuống.</small>
	</details>
	{#if needProject || needContact || value.length < 650}
		<div class="tips">
			<b>Gợi ý bổ sung trước khi gửi</b>
			{#if needContact}<p>Thêm email hoặc số điện thoại để nhà tuyển dụng liên hệ.</p>{/if}
			{#if needProject || value.length < 650}<p>
					Trong dự án gần nhất, bạn xử lý vấn đề gì? Bạn đã thay đổi phần nào và kiểm chứng kết quả
					ra sao?
				</p>{/if}
		</div>
	{/if}
	<div class="options">
		<button disabled={busy || !summary} on:click={() => save('docx')}>Tải Word</button>
		<button disabled={busy || !summary} on:click={() => save('pdf')}>Tải PDF</button>
	</div>
	{#if busy}<small role="status">Đang tạo tệp…</small>{/if}
	{#if error}<p role="alert">{error}</p>{/if}
</section>
<dialog bind:this={dialog} aria-label="Xem trước CV" on:close={() => pages.replaceChildren()}>
	<header>
		<strong>{style === 'modern' ? 'Hiện đại' : 'ATS một cột'}</strong>
		<button on:click={() => dialog.close()}>Đóng</button>
	</header>
	<div class="pages" bind:this={pages}></div>
</dialog>

<style>
	section {
		border: 1px solid #8885;
		border-radius: 14px;
		padding: 14px;
		display: grid;
		gap: 12px;
		grid-template-columns: minmax(0, 1fr);
	}
	.options {
		display: flex;
		gap: 8px;
		flex-wrap: wrap;
	}
	button,
	summary {
		min-height: 44px;
		cursor: pointer;
		border-radius: 9px;
		padding: 10px;
		display: flex;
		align-items: center;
		justify-content: center;
		gap: 8px;
	}
	button {
		border: 1px solid #8886;
		flex: 1;
		min-width: 105px;
		font-weight: 500;
	}
	button:hover,
	summary:hover {
		background: #8882;
	}
	button[aria-pressed='true'] {
		border-color: #138579;
		box-shadow: inset 0 0 0 1px #138579;
	}
	span {
		width: 19px;
		height: 24px;
		display: block;
		border: 1px solid #a0aec0;
		background: repeating-linear-gradient(white 0 3px, #bccad0 3px 4px);
		border-top: 6px solid #213e55;
	}
	span.split {
		border-left: 6px solid #93cfc8;
	}
	.identity {
		background: #132d46;
		color: #acf0e3;
		padding: 16px;
		border-radius: 8px;
		font-size: 13px;
	}
	.identity b {
		display: block;
		font-size: 21px;
		color: white;
	}
	button.preview {
		background: #08675f;
		color: white;
	}
	button:disabled {
		opacity: 0.5;
		cursor: default;
	}
	summary {
		display: list-item;
		padding-left: 0;
	}
	textarea {
		width: 100%;
		font: inherit;
		border: 1px solid #8886;
		padding: 10px;
		border-radius: 8px;
		margin: 8px 0;
		resize: vertical;
	}
	p,
	small,
	.tips {
		font-size: 13px;
		line-height: 1.55;
	}
	.tips {
		padding: 10px;
		background: #8881;
		border-radius: 8px;
	}
	dialog {
		margin: auto;
		width: min(820px, 96vw);
		max-height: 94dvh;
		overflow: auto;
		border-radius: 12px;
		background: #e9eef2;
		color: #132d46;
	}
	dialog::backdrop {
		background: #0f1d30aa;
	}
	header {
		background: white;
		display: flex;
		align-items: center;
		justify-content: space-between;
		padding: 8px 16px;
		position: sticky;
		top: 0;
	}
	header button {
		flex: none;
		min-width: 72px;
	}
	.pages {
		display: grid;
		gap: 15px;
		padding: 12px;
	}
	.pages :global(canvas) {
		width: 100%;
		height: auto;
		box-shadow: 0 2px 6px #142f4518;
	}
</style>

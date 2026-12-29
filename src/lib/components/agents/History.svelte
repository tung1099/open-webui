<script lang="ts">
	import ResumeDownload from './ResumeDownload.svelte';
	import { isResume, samplePrefix } from './resume';
	import { hanoiId, reportHTML } from './hanoi';
	import type { OfficeFormat } from './office';
	import { toast } from 'svelte-sonner';
	let exporting = '';
	async function download(turn: Turn, format: OfficeFormat | 'html' = 'html') {
		if (exporting) return;
		exporting = turn.id;
		try {
			const blob =
				format === 'html'
					? new Blob([reportHTML(turn)], { type: 'text/html;charset=utf-8' })
					: await (await import('./office')).officeFile(turn, format);
			const url = URL.createObjectURL(blob);
			const a = document.createElement('a');
			a.href = url;
			a.download = 'Ha-Noi-' + turn.id + '.' + format;
			a.click();
			setTimeout(() => URL.revokeObjectURL(url), 30000);
		} catch (e) {
			toast.error(String(e));
		} finally {
			exporting = '';
		}
	}
	import { downloadJSON } from './exchange';
	export let inspectRun: ((t: Turn) => void) | undefined = undefined;
	import { itemsOf, type Trace, type Turn } from './workflow';
	export let turns: Turn[];
	export let resume: ((turn: Turn) => void) | undefined = undefined;
	const outputOf = (step: Trace) => step.output ?? itemsOf(step);
	function format(value: unknown) {
		return typeof value === 'string' ? value : JSON.stringify(value, null, 2);
	}
</script>

{#if turns.length > 1}<button
		on:click={() => downloadJSON('conversation-' + turns[0].thread + '.json', [...turns].reverse())}
		>↓ Tải trace hội thoại ({turns.length} lượt)</button
	>{/if}
{#each turns as turn (turn.id)}
	<article>
		<header>
			<strong>{turn.name}</strong><span
				>{new Date(turn.start).toLocaleString('vi-VN')} · {turn.ms} ms</span
			>
		</header>
		{#if isResume(turn) && turn.input.length > 300}<details>
				<summary>Hồ sơ đầu vào</summary>
				<p class="question">{turn.input}</p>
			</details>{:else if turn.input}<p class="question">{turn.input}</p>{/if}
		{#if !turn.error && isResume(turn)}<ResumeDownload
				demo={turn.input.startsWith(samplePrefix)}
				answer={turn.answer}
			/>{/if}
		{#if !turn.error && isResume(turn)}
			<details>
				<summary>Phản hồi gốc của model</summary>
				<p>{turn.answer}</p>
			</details>
		{:else}<p class:failed={turn.error}>{turn.error || turn.answer}</p>{/if}
		{#if (turn.workflow?.template ?? turn.flowId) === hanoiId && !turn.error}<button
				on:click={() => download(turn)}>↓ Tải báo cáo HTML</button
			>
			{#each ['docx', 'xlsx', 'pptx'] as format}<button
					disabled={!!exporting}
					on:click={() => download(turn, format as OfficeFormat)}>↓ {format.toUpperCase()}</button
				>{/each}
			{#if exporting === turn.id}<small>Đang tạo tệp…</small>{/if}
		{/if}
		<div class="flex flex-wrap gap-3">
			<button on:click={() => downloadJSON('trace-' + turn.id + '.json', turn)}
				>↓ Tải trace JSON</button
			>
			{#if turn.workflow && inspectRun}<button on:click={() => inspectRun?.(turn)}
					>Xem trên sơ đồ</button
				>{/if}
		</div>
		<details>
			<summary>Trace · {turn.trace.length} bước · {turn.error ? 'Lỗi' : 'Thành công'}</summary>
			<small>Mã lượt {turn.id}</small>
			{#each turn.trace as step, i}
				<details class:failed={step.error}>
					<summary>{i + 1}. {step.label} · {step.kind} · {step.ms} ms</summary>
					<small
						>{new Date(step.start).toLocaleTimeString('vi-VN')} · {step.kind === 'ai'
							? 'Prompt và tham số'
							: 'Đầu vào'}</small
					>
					<pre>{format(step.input ?? step.received)}</pre>
					{#if outputOf(step) !== undefined}<small>Đầu ra</small>
						<pre>{format(outputOf(step))}</pre>{/if}
					<details>
						<summary>JSON đầy đủ</summary>
						<pre>{format(step)}</pre>
					</details>
					{#if step.error}<p>{step.error}</p>{/if}
				</details>
			{/each}
		</details>
		{#if resume}<button on:click={() => resume?.(turn)}>Tiếp tục hội thoại →</button>{/if}
	</article>
{:else}<p>Chưa có lượt chạy.</p>{/each}

<style>
	article {
		border: 1px solid #8884;
		border-radius: 15px;
		padding: 14px;
		margin-bottom: 12px;
		overflow-wrap: anywhere;
	}
	header {
		display: flex;
		justify-content: space-between;
		flex-wrap: wrap;
		gap: 5px;
	}
	span,
	small {
		font-size: 12px;
		opacity: 0.72;
	}
	p {
		white-space: pre-wrap;
		margin: 10px 0;
		line-height: 1.55;
	}
	.question {
		background: #8972ea1a;
		border-radius: 10px;
		padding: 10px;
	}
	details {
		border-top: 1px solid #8883;
		padding: 9px 0 0;
		margin-top: 9px;
	}
	summary,
	button {
		cursor: pointer;
		font-weight: 500;
	}
	button {
		margin-top: 12px;
		color: #8970e8;
	}
	pre {
		white-space: pre-wrap;
		overflow-wrap: anywhere;
		background: #8881;
		border-radius: 8px;
		padding: 9px;
		font: 12px/1.6 monospace;
		margin: 5px 0;
	}
	.failed {
		color: #dc5252;
	}
</style>

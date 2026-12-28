<script lang="ts">
	import type { Turn } from './workflow';
	export let turns: Turn[];
	export let resume: ((turn: Turn) => void) | undefined = undefined;
	function format(value: unknown) {
		return typeof value === 'string' ? value : JSON.stringify(value, null, 2);
	}
</script>

{#each turns as turn (turn.id)}
	<article>
		<header>
			<strong>{turn.name}</strong><span
				>{new Date(turn.start).toLocaleString('vi-VN')} · {turn.ms} ms</span
			>
		</header>
		<p class="question">{turn.input}</p>
		<p class:failed={turn.error}>{turn.error || turn.answer}</p>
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
					<pre>{format(step.input)}</pre>
					{#if step.output !== undefined}<small>Đầu ra</small>
						<pre>{format(step.output)}</pre>{/if}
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

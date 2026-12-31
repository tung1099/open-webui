<script lang="ts">
	import { onMount } from 'svelte';
	import { dev } from '$app/environment';
	import {
		createMcpKey,
		deleteMcpKey,
		getMcpConnection,
		type McpConnection
	} from '$lib/apis/workflows';
	import { getAccessToken } from '$lib/stores/session';
	import Dialog from './Dialog.svelte';
	import { setups } from './mcp';
	export let close: () => void;
	let connection: McpConnection | undefined;
	let name = '';
	/** A new key. The server keeps only its hash, so this is the one time it can be read. */
	let key = '';
	let keyId = '';
	let app = 0;
	let copied = '';
	let error = '';
	let busy = false;
	async function attempt(action: () => Promise<unknown>) {
		busy = true;
		error = '';
		try {
			await action();
			connection = await getMcpConnection(getAccessToken());
		} catch (e) {
			error = (e as Error).message;
		} finally {
			busy = false;
		}
	}
	onMount(() => attempt(async () => {}));
	const create = () =>
		attempt(async () => {
			({ key, id: keyId } = await createMcpKey(getAccessToken(), name.trim() || 'Ứng dụng AI'));
			name = '';
		});
	async function copy(text: string) {
		try {
			await navigator.clipboard.writeText(text);
			copied = text;
			setTimeout(() => (copied = ''), 2000);
		} catch {
			error = 'Trình duyệt không cho sao chép. Chọn và sao chép bằng tay.';
		}
	}
	const day = (seconds: number) => new Date(seconds * 1000).toLocaleString('vi-VN');
	$: url = connection
		? // The development server passes requests on, but AI apps should not depend on it.
			(connection.site || (dev ? connection.server : window.location.origin)) + connection.path
		: '';
	$: setup = setups(url, key || '<khóa>')[app];
</script>

<Dialog title="Kết nối MCP" {close}>
	<p>
		Cho Claude, Cursor và ứng dụng AI khác gọi Agent của bạn. Ứng dụng gửi yêu cầu, Agent chạy trên
		máy chủ này rồi trả kết quả.
	</p>
	{#if error}<p class="error" role="alert">{error}</p>{/if}
	{#if connection}
		{#if !connection.allowed}<p class="error">
				Quản trị viên chưa cho phép tài khoản này nhận yêu cầu từ bên ngoài.
			</p>{/if}
		<h3>1. Agent gọi được</h3>
		<ul>
			{#each connection.tools as t (t.id)}
				<li><span><b>{t.title}</b><small>{t.name} · {t.description}</small></span></li>
			{:else}<li>
					<span
						>Chưa có. Mở Agent, chọn bước kích hoạt, đánh dấu “Cho ứng dụng AI gọi qua MCP”, rồi lưu
						và bật Agent.</span
					>
				</li>{/each}
		</ul>
		<h3>2. Khóa</h3>
		{#if connection.keys.length}<ul>
				{#each connection.keys as k (k.id)}
					<li>
						<span
							><b>{k.name}</b><small
								>Tạo {day(k.created_at)} · {k.last_used_at
									? 'Dùng lần cuối ' + day(k.last_used_at)
									: 'Chưa dùng'}</small
							></span
						>
						<button
							class="error"
							disabled={busy}
							on:click={() => {
								if (confirm('Xóa khóa “' + k.name + '”? Ứng dụng dùng khóa này bị ngắt ngay.'))
									attempt(async () => {
										await deleteMcpKey(getAccessToken(), k.id);
										if (k.id === keyId) key = '';
									});
							}}>Xóa</button
						>
					</li>
				{/each}
			</ul>{/if}
		{#if key}
			<p class="new" role="status">
				Khóa mới, chỉ hiện lần này: <code>{key}</code>
				<button on:click={() => copy(key)}>{copied === key ? 'Đã sao chép' : 'Sao chép'}</button>
			</p>
		{/if}
		<form class="create" on:submit|preventDefault={create}>
			<input
				maxlength="100"
				aria-label="Tên khóa"
				placeholder="Tên ứng dụng, ví dụ Claude"
				bind:value={name}
			/>
			<button class="primary" disabled={busy || !connection.allowed}>＋ Tạo khóa</button>
		</form>
		<small>Ai có khóa đều chạy được các Agent ở mục 1 và đọc kết quả của chúng.</small>
		<h3>3. Thêm vào ứng dụng</h3>
		<div class="apps">
			{#each setups(url, key) as s, i}<button
					class:primary={app === i}
					aria-pressed={app === i}
					on:click={() => (app = i)}>{s.app}</button
				>{/each}
		</div>
		<p>{setup.note}</p>
		<pre>{setup.text}</pre>
		<button on:click={() => copy(setup.text)}
			>{copied === setup.text ? 'Đã sao chép' : 'Sao chép'}</button
		>
		{#if !key}<small>Thay {'<khóa>'} bằng khóa của bạn, hoặc tạo khóa mới để điền sẵn.</small>{/if}
	{:else if !error}<p>Đang tải…</p>{/if}
</Dialog>

<style>
	h3 {
		margin: 16px 0 4px;
		font-weight: 600;
	}
	.create,
	.apps {
		display: flex;
		flex-wrap: wrap;
		gap: 8px;
		margin-bottom: 8px;
	}
	.create input {
		flex: 1;
	}
	.new {
		opacity: 1;
		padding: 10px;
		border-radius: 8px;
		background: #16a34a20;
		overflow-wrap: anywhere;
	}
	pre {
		padding: 10px;
		margin-bottom: 8px;
		border-radius: 8px;
		background: #8882;
		font-size: 12px;
		white-space: pre-wrap;
		overflow-wrap: anywhere;
	}
</style>

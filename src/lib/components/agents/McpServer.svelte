<script lang="ts">
	import {
		getToolServerConnections,
		setToolServerConnections,
		verifyToolServerConnection
	} from '$lib/apis/configs';
	import { getAccessToken } from '$lib/stores/session';
	import { slugify } from '$lib/utils';
	import Dialog from './Dialog.svelte';
	export let added: () => Promise<void>;
	export let close: () => void;
	/** Public servers that need no key, to try with. */
	const samples = [
		{ name: 'DeepWiki', url: 'https://mcp.deepwiki.com/mcp' },
		{ name: 'Microsoft Learn', url: 'https://learn.microsoft.com/api/mcp' }
	];
	let name = '';
	let url = '';
	let key = '';
	let error = '';
	let busy = false;
	async function add() {
		busy = true;
		error = '';
		const token = getAccessToken();
		const base = slugify(name.replace(/[đĐ]/g, 'd')) || 'mcp';
		const connection = (id: string) => ({
			type: 'mcp',
			url: url.trim(),
			spec_type: 'url',
			spec: '',
			path: 'openapi.json',
			auth_type: key ? 'bearer' : 'none',
			key,
			config: { enable: true, function_name_filter_list: '', access_grants: [] },
			info: { id, name: name.trim(), description: '' }
		});
		try {
			await verifyToolServerConnection(token, connection(base)).catch(() => {
				throw Error('Không kết nối được. Kiểm tra lại địa chỉ và khóa.');
			});
			const servers = (await getToolServerConnections(token))?.TOOL_SERVER_CONNECTIONS ?? [];
			const used = servers.map((s: { info?: { id?: string } }) => s.info?.id);
			let id = base;
			for (let i = 2; used.includes(id); i++) id = base + '-' + i;
			await setToolServerConnections(token, {
				TOOL_SERVER_CONNECTIONS: [...servers, connection(id)]
			});
			await added();
			close();
		} catch (e) {
			error = e instanceof Error ? e.message : 'Không lưu được máy chủ: ' + String(e);
		} finally {
			busy = false;
		}
	}
</script>

<Dialog title="Thêm máy chủ MCP" {close}>
	<p>
		Máy chủ MCP cho Agent dùng thêm công cụ, như tra tài liệu hoặc đọc dữ liệu của dịch vụ khác. Lấy
		địa chỉ và khóa ở trang của dịch vụ đó.
	</p>
	{#if error}<p class="error" role="alert">{error}</p>{/if}
	<form autocomplete="off" on:submit|preventDefault={add}>
		<label>Tên gợi nhớ<input required maxlength="100" bind:value={name} /></label>
		<label
			>Địa chỉ<input
				required
				type="url"
				pattern="https?://.+"
				placeholder="https://mcp.example.com/mcp"
				bind:value={url}
			/></label
		>
		<label
			>Khóa<input
				type="password"
				autocomplete="new-password"
				placeholder="Để trống nếu máy chủ không cần"
				bind:value={key}
			/></label
		>
		<div class="samples">
			<small>Thử ngay, không cần khóa:</small>
			{#each samples as s}<button
					type="button"
					on:click={() => {
						({ name, url } = s);
						key = '';
					}}>{s.name}</button
				>{/each}
		</div>
		<footer>
			<button type="button" on:click={close}>Hủy</button>
			<button class="primary" disabled={busy}>{busy ? 'Đang kiểm tra…' : 'Kiểm tra và thêm'}</button
			>
		</footer>
	</form>
	<p>
		Cần máy chủ có địa chỉ http hoặc https. Loại chạy bằng lệnh npx, uvx chưa dùng được ở đây. Sửa,
		xóa, chia sẻ hoặc đăng nhập OAuth ở
		<a href="/admin/settings/integrations" target="_blank">Cài đặt quản trị</a>.
	</p>
</Dialog>

<style>
	.samples {
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		gap: 8px;
	}
	a {
		text-decoration: underline;
	}
</style>

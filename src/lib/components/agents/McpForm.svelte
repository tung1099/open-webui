<script lang="ts">
	import { getContext } from 'svelte';
	import { getToolSpecs } from '$lib/apis/tools';
	import { getAccessToken } from '$lib/stores/session';
	import type { ResourceContext } from './canvas';
	import { argumentsFor, inputsOf, isMcpServer, type McpTool } from './mcp';
	import type { Step } from './workflow';
	export let data: Step;
	export let change: (patch: Partial<Step>) => void;
	const { resources, addServer } = getContext<ResourceContext>('resources');

	let tools: McpTool[] | undefined;
	let error = '';
	async function load(server: string | undefined) {
		tools = undefined;
		error = '';
		if (!server) return;
		try {
			const found = await getToolSpecs(getAccessToken(), server);
			if (server === data.server) tools = found;
		} catch {
			if (server === data.server)
				error = 'Không tải được công cụ. Máy chủ có thể đang tắt, sai khóa hoặc cần đăng nhập.';
		}
	}
	const text = (e: Event) =>
		(e.currentTarget as HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement).value;
	const set = (name: string, value: string) =>
		change({ arguments: { ...data.arguments, [name]: value } });
	const uid = Math.random().toString(36).slice(2);
	// Through a value of its own: `data` is new on every edit, and the list should load only for a new server.
	$: server = data.server;
	$: load(server);
	$: servers = $resources.tools.filter((t) => isMcpServer(t.id));
	$: tool = tools?.find((t) => t.name === data.tool);
	// Without the tool's own list, what was filled in before still shows.
	$: saved = Object.entries(data.arguments ?? {}).filter(([, value]) => !tool || value);
	$: inputs = inputsOf(tool, data.tool ? saved.map(([name]) => name) : []);
</script>

<div class="with">
	<label
		>Máy chủ MCP<select
			value={data.server ?? ''}
			on:change={(e) => change({ server: text(e) || undefined, tool: undefined })}
		>
			<option value="">{servers.length ? 'Chọn máy chủ' : 'Chưa có máy chủ'}</option>
			{#if data.server && !servers.some((s) => s.id === data.server)}<option value={data.server}
					>{data.server} (không khả dụng)</option
				>{/if}
			{#each servers as s (s.id)}<option value={s.id}>{s.name || s.id}</option>{/each}
		</select></label
	>
	{#if addServer}<button type="button" on:click={addServer}>＋ Thêm máy chủ</button>{/if}
</div>
{#if !servers.length && !addServer}<small
		>Nhờ quản trị viên thêm máy chủ MCP và chia sẻ cho bạn.</small
	>{/if}
{#if error}
	<small role="alert"
		>{error} <button type="button" on:click={() => load(data.server)}>Thử lại</button></small
	>
{:else if data.server}
	<label
		>Công cụ<select
			disabled={!tools}
			value={data.tool ?? ''}
			on:change={(e) => {
				const next = tools?.find((t) => t.name === text(e));
				change({ tool: next?.name, arguments: argumentsFor(next, data.arguments) });
			}}
		>
			<option value="">{tools ? 'Chọn công cụ' : 'Đang tải…'}</option>
			{#if data.tool && !tool}<option value={data.tool}
					>{data.tool}{tools ? ' (không còn)' : ''}</option
				>{/if}
			{#each tools ?? [] as t (t.name)}<option value={t.name}>{t.name}</option>{/each}
		</select></label
	>
	{#if tool?.description}<small class="about">{tool.description}</small>{/if}
{/if}
{#each inputs as input (input.name)}
	<label
		>{input.name}{input.required ? ' *' : ''}
		{#if input.long}<textarea
				data-expression
				rows="3"
				placeholder={input.hint}
				value={data.arguments?.[input.name] ?? ''}
				on:input={(e) => set(input.name, text(e))}
			></textarea>{:else}<input
				data-expression
				placeholder={input.hint}
				list={input.choices.length ? uid + input.name : undefined}
				value={data.arguments?.[input.name] ?? ''}
				on:input={(e) => set(input.name, text(e))}
			/>{/if}</label
	>
	{#if input.choices.length}<datalist id={uid + input.name}>
			{#each input.choices as c}<option value={c}></option>{/each}
		</datalist>{/if}
	{#if input.note}<small class="about">{input.note}</small>{/if}
{/each}
<small
	>Máy chủ gọi công cụ một lần cho mỗi mục. Kết quả là danh sách sẽ tách thành nhiều mục. Ô để trống
	không được gửi, trừ ô có dấu *.</small
>

<style>
	.about {
		display: -webkit-box;
		overflow: hidden;
		line-clamp: 4;
		-webkit-line-clamp: 4;
		-webkit-box-orient: vertical;
		white-space: pre-line;
		overflow-wrap: anywhere;
	}
</style>

<script lang="ts" context="module">
	/** `item.a["b c"][0]` as Python reads it. */
	const pythonPath = (path: string) =>
		path.replace(/\.([\p{L}_][\p{L}\p{N}_$-]*)/gu, (_, key) => '["' + key + '"]');
</script>

<script lang="ts">
	import { getContext, tick } from 'svelte';
	import type { ResourceContext } from './canvas';
	import { methods } from './exchange';
	import {
		fieldsOf,
		hasExpression,
		isUnary,
		operators,
		render,
		rootOf,
		type Operator
	} from './expression';
	import McpForm from './McpForm.svelte';
	import TriggerForm from './TriggerForm.svelte';
	import type { Condition, Step } from './workflow';
	export let data: Step;
	export let change: (patch: Partial<Step>) => void;
	/** Items that reached this step in the last run. */
	export let sample: unknown[] | undefined;
	/** What the steps before this one returned in the last run, by name. */
	export let outputs: Map<string, unknown[]>;
	export let hideModel = false;
	const { resources, manageKeys, addServer } = getContext<ResourceContext>('resources');

	let headerText = Object.entries(data.headers ?? {})
		.map(([k, v]) => k + ': ' + v)
		.join('\n');
	let headerError = '';
	function setHeaders() {
		const headers: Record<string, string> = {};
		headerError = '';
		for (const line of headerText.split('\n').filter((l) => l.trim())) {
			const [, name, value] = line.match(/^\s*([\w!#$%&'*+.^`|~-]+)\s*:\s*(.*)$/) ?? [];
			if (!name) headerError = 'Chưa lưu dòng “' + line.trim() + '”. Viết dạng Tên: giá trị.';
			else headers[name] = value.trim();
		}
		change({ headers });
	}
	type Field = HTMLInputElement | HTMLTextAreaElement;
	let last: Field | undefined;
	let draft = '';
	const watch = (e: Event) => {
		const field = e.target;
		if (
			(field instanceof HTMLInputElement || field instanceof HTMLTextAreaElement) &&
			field.dataset.expression !== undefined
		) {
			last = field;
			draft = field.value;
		}
	};
	async function put(text: string) {
		if (!last) return;
		const at = last.selectionStart ?? last.value.length;
		last.setRangeText(text, at, last.selectionEnd ?? at, 'end');
		last.dispatchEvent(new Event('input', { bubbles: true }));
		await tick();
		last.focus();
	}
	const text = (e: Event) => (e.currentTarget as Field | HTMLSelectElement).value;
	const checked = (e: Event) => (e.currentTarget as HTMLInputElement).checked || undefined;
	const number = (e: Event, least: number) =>
		Math.max(least, Number((e.currentTarget as Field).value) || least);
	const replace = <T,>(list: T[], index: number, patch: Partial<T>) =>
		list.map((item, i) => (i === index ? { ...item, ...patch } : item));
	const without = <T,>(list: T[], index: number) => list.filter((_, i) => i !== index);

	$: conditions = data.conditions ?? [];
	$: rules = data.rules ?? [];
	$: setConditions = (next: Condition[]) => change({ conditions: next });
	$: groups = [
		...(sample?.length ? [{ name: '', fields: fieldsOf(sample[0]) }] : []),
		...[...outputs].flatMap(([name, items]) => {
			const root = rootOf(name);
			return root && items.length ? [{ name, fields: fieldsOf(items[0], root) }] : [];
		})
	];
	$: preview = previewOf(draft, sample, outputs);
	function previewOf(draft: string, sample: unknown[] | undefined, nodes: typeof outputs) {
		if (!last || data.kind === 'code' || !sample || !hasExpression(draft)) return undefined;
		try {
			return { text: render(draft, { items: sample, nodes }), error: false };
		} catch (e) {
			return { text: (e as Error).message, error: true };
		}
	}
	$: writes = [
		'ai',
		'http',
		'set',
		'if',
		'filter',
		'switch',
		'wait',
		'stop',
		'output',
		'code',
		'mail',
		'sendmail',
		'mcp'
	].includes(data.kind);
	$: fallible = [
		'ai',
		'http',
		'code',
		'set',
		'subflow',
		'if',
		'switch',
		'mail',
		'sendmail',
		'mcp'
	].includes(data.kind);
	$: mailboxes = $resources.credentials.filter((c) => c.type === 'gmail');
</script>

<div class="form" on:focusin={watch} on:input={watch}>
	<label
		>Tên bước<input
			maxlength="200"
			value={data.label}
			on:change={(e) => change({ label: text(e).trim() || data.label })}
		/></label
	>
	{#if data.kind === 'input'}
		<TriggerForm {data} {change} />
	{:else if data.kind === 'ai'}
		{#if !hideModel}<label
				>Model<select
					value={data.model ?? ''}
					on:change={(e) => change({ model: text(e) || undefined })}
				>
					<option value="">Chọn model</option>
					{#if data.model && !$resources.models.some((m) => m.id === data.model)}<option
							value={data.model}>{data.model} (không khả dụng)</option
						>{/if}
					{#each $resources.models as m}<option value={m.id}>{m.name || m.id}</option>{/each}
				</select></label
			>{/if}
		<label
			>Chỉ dẫn cho AI<textarea
				data-expression
				rows="5"
				placeholder="Bạn là trợ lý…"
				value={data.prompt ?? ''}
				on:input={(e) => change({ prompt: text(e) })}
			></textarea></label
		>
		<small>Mỗi mục từ bước trước được gửi thành một tin nhắn, AI trả lời từng mục.</small>
		<fieldset>
			<legend>Công cụ AI được gọi</legend>
			{#each $resources.tools as tool (tool.id)}
				<label class="check"
					><input
						type="checkbox"
						checked={data.tools?.includes(tool.id)}
						on:change={(e) => {
							const rest = (data.tools ?? []).filter((id) => id !== tool.id);
							const tools = checked(e) ? [...rest, tool.id] : rest;
							change({ tools: tools.length ? tools : undefined });
						}}
					/>
					{tool.name || tool.id}</label
				>
			{:else}<small>Chưa có công cụ nào. Thêm trong Workspace → Tools hoặc thêm máy chủ MCP.</small
				>{/each}
			{#each (data.tools ?? []).filter((id) => !$resources.tools.some((t) => t.id === id)) as id}
				<label class="check"
					><input
						type="checkbox"
						checked
						on:change={() => {
							const tools = data.tools?.filter((x) => x !== id);
							change({ tools: tools?.length ? tools : undefined });
						}}
					/>
					{id} (không khả dụng)</label
				>
			{/each}
			{#if addServer}<button type="button" on:click={addServer}>＋ Thêm máy chủ MCP</button>{/if}
		</fieldset>
		<label class="check"
			><input
				type="checkbox"
				checked={!!data.json}
				on:change={(e) => change({ json: checked(e) })}
			/> Đọc câu trả lời thành JSON</label
		>
	{:else if data.kind === 'http'}
		<div class="row">
			<label
				>Method<select value={data.method ?? 'GET'} on:change={(e) => change({ method: text(e) })}>
					{#each methods as m}<option>{m}</option>{/each}
				</select></label
			>
			<label
				>URL<input
					data-expression
					placeholder="https://api.example.com/items"
					value={data.url ?? ''}
					on:input={(e) => change({ url: text(e) })}
				/></label
			>
		</div>
		<div class="with">
			<label
				>Khóa truy cập<select
					value={data.credential ?? ''}
					on:change={(e) => change({ credential: text(e) || undefined })}
				>
					<option value="">Không dùng</option>
					{#if data.credential && !$resources.credentials.some((c) => c.id === data.credential)}<option
							value={data.credential}>Khóa đã bị xóa</option
						>{/if}
					{#each $resources.credentials.filter((c) => c.type !== 'gmail') as c (c.id)}<option
							value={c.id}>{c.name} · {c.domain}</option
						>{/each}
				</select></label
			>
			<button type="button" on:click={manageKeys}>Quản lý khóa</button>
		</div>
		<label
			>Header, mỗi dòng một mục<textarea
				data-expression
				rows="2"
				placeholder="Accept: application/json"
				bind:value={headerText}
				on:input={setHeaders}
			></textarea></label
		>
		{#if headerError}<small role="alert">{headerError}</small>{/if}
		{#if (data.method ?? 'GET') !== 'GET'}<label
				>Body JSON<textarea
					data-expression
					rows="5"
					placeholder={'{"text": "{{ $json }}"}'}
					value={data.body ?? ''}
					on:input={(e) => change({ body: text(e) })}
				></textarea></label
			>{/if}
		<small
			>Máy chủ gọi API một lần cho mỗi mục. Phản hồi là danh sách sẽ tách thành nhiều mục. Đặt khóa
			trong Khóa truy cập, không viết vào URL hay header.</small
		>
	{:else if data.kind === 'code'}
		<label
			>Mã Python<textarea
				data-expression
				rows="12"
				spellcheck="false"
				value={data.code ?? ''}
				on:input={(e) => change({ code: text(e) })}
				on:keydown={(e) => {
					if (e.key !== 'Tab' || e.shiftKey) return;
					e.preventDefault();
					const at = e.currentTarget;
					at.setRangeText('    ', at.selectionStart, at.selectionEnd, 'end');
					at.dispatchEvent(new Event('input', { bubbles: true }));
				}}
			></textarea></label
		>
		<small
			>Có sẵn items (danh sách mục), item (mục đầu) và now. Dòng cuối cùng là giá trị trả về, một
			danh sách sẽ thành nhiều mục. Mã chạy trong hộp cát, không truy cập mạng hay tệp. Dùng print
			để ghi nhật ký.</small
		>
	{:else if data.kind === 'set'}
		<label
			>Cách tạo dữ liệu<select
				value={data.fields ? 'fields' : 'value'}
				on:change={(e) =>
					text(e) === 'fields'
						? change({ fields: [{ name: '', value: '' }], value: undefined })
						: change({ fields: undefined, keep: undefined, value: '{{ $json }}' })}
			>
				<option value="fields">Từng trường</option>
				<option value="value">Văn bản hoặc JSON</option>
			</select></label
		>
		{#if data.fields}
			{#each data.fields as field, i}
				<div class="line">
					<input
						aria-label="Tên trường"
						placeholder="tên"
						value={field.name}
						on:input={(e) => change({ fields: replace(data.fields ?? [], i, { name: text(e) }) })}
					/>
					<input
						data-expression
						aria-label="Giá trị"
						placeholder={'{{ $json.name }}'}
						value={field.value}
						on:input={(e) => change({ fields: replace(data.fields ?? [], i, { value: text(e) }) })}
					/>
					<button
						type="button"
						aria-label="Xóa trường"
						on:click={() => change({ fields: without(data.fields ?? [], i) })}>✕</button
					>
				</div>
			{/each}
			<button
				type="button"
				on:click={() => change({ fields: [...(data.fields ?? []), { name: '', value: '' }] })}
				>＋ Thêm trường</button
			>
			<label class="check"
				><input
					type="checkbox"
					checked={!!data.keep}
					on:change={(e) => change({ keep: checked(e) })}
				/> Giữ các trường có sẵn của mục</label
			>
		{:else}
			<label
				>Nội dung đầu ra<textarea
					data-expression
					rows="7"
					placeholder={'Khách {{ $json.name }} đặt {{ $json.total }} đồng'}
					value={data.value ?? ''}
					on:input={(e) => change({ value: text(e) })}
				></textarea></label
			>
		{/if}
	{:else if data.kind === 'if' || data.kind === 'filter'}
		{#each conditions as condition, i}
			<fieldset>
				<legend>Điều kiện {i + 1}</legend>
				<input
					data-expression
					aria-label="Giá trị"
					placeholder={'{{ $json.status }}'}
					value={condition.left}
					on:input={(e) => setConditions(replace(conditions, i, { left: text(e) }))}
				/>
				<select
					aria-label="Phép so sánh"
					value={condition.op}
					on:change={(e) => setConditions(replace(conditions, i, { op: text(e) as Operator }))}
				>
					{#each Object.entries(operators) as [key, name]}<option value={key}>{name}</option>{/each}
				</select>
				{#if !isUnary(condition.op)}<input
						data-expression
						aria-label="So với"
						placeholder="So với"
						value={condition.right}
						on:input={(e) => setConditions(replace(conditions, i, { right: text(e) }))}
					/>{/if}
				{#if conditions.length > 1}<button
						type="button"
						on:click={() => setConditions(without(conditions, i))}>Xóa điều kiện</button
					>{/if}
			</fieldset>
		{/each}
		<button
			type="button"
			on:click={() => setConditions([...conditions, { left: '', op: 'contains', right: '' }])}
			>＋ Thêm điều kiện</button
		>
		{#if conditions.length > 1}<label
				>Kết hợp<select
					value={data.combine ?? 'and'}
					on:change={(e) => change({ combine: text(e) === 'or' ? 'or' : undefined })}
				>
					<option value="and">Thỏa tất cả</option>
					<option value="or">Thỏa ít nhất một</option>
				</select></label
			>{/if}
		<small
			>{data.kind === 'if'
				? 'Từng mục đi theo cổng Đúng hoặc Sai.'
				: 'Chỉ mục thỏa điều kiện đi tiếp.'} Phép “rỗng” cũng đúng khi thiếu trường.</small
		>
	{:else if data.kind === 'switch'}
		<label
			>Giá trị<input
				data-expression
				placeholder={'{{ $json.type }}'}
				value={data.left ?? ''}
				on:input={(e) => change({ left: text(e) })}
			/></label
		>
		{#each rules as rule, i}
			<div class="line">
				<select
					aria-label="Phép so sánh"
					value={rule.op}
					on:change={(e) => change({ rules: replace(rules, i, { op: text(e) as Operator }) })}
				>
					{#each Object.entries(operators) as [key, name]}<option value={key}>{name}</option>{/each}
				</select>
				<input
					data-expression
					aria-label="So với"
					placeholder={'Cổng ' + (i + 1)}
					disabled={isUnary(rule.op)}
					value={rule.right}
					on:input={(e) => change({ rules: replace(rules, i, { right: text(e) }) })}
				/>
				<button
					type="button"
					aria-label="Xóa cổng cuối"
					disabled={rules.length < 2 || i < rules.length - 1}
					on:click={() => change({ rules: without(rules, i) })}>✕</button
				>
			</div>
		{/each}
		<button
			type="button"
			disabled={rules.length >= 20}
			on:click={() => change({ rules: [...rules, { op: 'equals', right: '' }] })}
			>＋ Thêm cổng</button
		>
		<small>Mỗi mục đi theo quy tắc đầu tiên khớp. Mục không khớp đi theo cổng Còn lại.</small>
	{:else if data.kind === 'list'}
		<label
			>Thao tác<select
				value={data.operation ?? 'split'}
				on:change={(e) => change({ operation: text(e) as Step['operation'] })}
			>
				<option value="split">Tách một danh sách thành nhiều mục</option>
				<option value="aggregate">Gom các mục thành một danh sách</option>
				<option value="sort">Sắp xếp</option>
				<option value="limit">Giới hạn số mục</option>
				<option value="unique">Bỏ mục trùng</option>
			</select></label
		>
		{#if data.operation === 'limit'}
			<div class="row">
				<label
					>Số mục<input
						type="number"
						min="1"
						value={data.count ?? 1}
						on:change={(e) => change({ count: number(e, 1) })}
					/></label
				>
				<label
					>Lấy<select
						value={data.last ? 'last' : 'first'}
						on:change={(e) => change({ last: text(e) === 'last' || undefined })}
					>
						<option value="first">Các mục đầu</option>
						<option value="last">Các mục cuối</option>
					</select></label
				>
			</div>
		{:else}
			<label
				>Trường<input
					placeholder="data.items"
					value={data.field ?? ''}
					on:input={(e) => change({ field: text(e) })}
				/></label
			>
			<small>Để trống để dùng cả mục.</small>
		{/if}
		{#if data.operation === 'sort'}<label class="check"
				><input
					type="checkbox"
					checked={!!data.descending}
					on:change={(e) => change({ descending: checked(e) })}
				/> Từ lớn đến nhỏ</label
			>{/if}
	{:else if data.kind === 'merge'}
		<label
			>Cách ghép<select
				value={data.mode ?? 'append'}
				on:change={(e) => change({ mode: text(e) as Step['mode'] })}
			>
				<option value="append">Nối tiếp các mục</option>
				<option value="position">Ghép theo thứ tự</option>
				<option value="key">Ghép các mục có cùng giá trị</option>
			</select></label
		>
		{#if data.mode === 'key'}<label
				>Trường so khớp<input
					placeholder="id"
					value={data.field ?? ''}
					on:input={(e) => change({ field: text(e) })}
				/></label
			>{/if}
		<small>Nối nhiều nhánh vào bước này. Bước chờ mọi nhánh có dữ liệu rồi mới chạy.</small>
	{:else if data.kind === 'loop'}
		<label
			>Số mục mỗi vòng<input
				type="number"
				min="1"
				value={data.size ?? 1}
				on:change={(e) => change({ size: number(e, 1) })}
			/></label
		>
		<small
			>Đặt các bước cần lặp sau cổng Lặp và nối bước cuối quay lại node này. Khi hết mục, kết quả
			của mọi vòng đi ra cổng Xong.</small
		>
	{:else if data.kind === 'wait'}
		<label
			>Số giây chờ<input
				data-expression
				value={data.seconds ?? '1'}
				on:input={(e) => change({ seconds: text(e) })}
			/></label
		>
		<small>Tối đa 3600 giây.</small>
	{:else if data.kind === 'subflow'}
		<label
			>Luồng<select
				value={data.workflow ?? ''}
				on:change={(e) => change({ workflow: text(e) || undefined })}
			>
				<option value="">Chọn luồng</option>
				{#if data.workflow && !$resources.flows.some((f) => f.id === data.workflow)}<option
						value={data.workflow}>Luồng không còn</option
					>{/if}
				{#each $resources.flows as f (f.id)}<option value={f.id}>{f.name}</option>{/each}
			</select></label
		>
		<small>Chạy bản đã lưu của luồng đó với các mục hiện có, rồi nhận lại kết quả của nó.</small>
	{:else if data.kind === 'mcp'}
		<McpForm {data} {change} />
	{:else if data.kind === 'mail' || data.kind === 'sendmail'}
		<div class="with">
			<label
				>Hộp thư<select
					value={data.credential ?? ''}
					on:change={(e) => change({ credential: text(e) || undefined })}
				>
					<option value=""
						>{mailboxes.length === 1
							? 'Hộp thư duy nhất: ' + mailboxes[0].name
							: mailboxes.length
								? 'Chọn hộp thư'
								: 'Chưa có hộp thư'}</option
					>
					{#if data.credential && !mailboxes.some((c) => c.id === data.credential)}<option
							value={data.credential}>Khóa đã bị xóa</option
						>{/if}
					{#each mailboxes as c (c.id)}<option value={c.id}>{c.name}</option>{/each}
				</select></label
			>
			<button type="button" on:click={manageKeys}
				>{mailboxes.length ? 'Quản lý khóa' : '＋ Thêm Gmail'}</button
			>
		</div>
		{#if data.kind === 'mail'}
			<label
				>Tìm thư<input
					data-expression
					placeholder="in:inbox -category:promotions"
					value={data.query ?? ''}
					on:input={(e) => change({ query: text(e) || undefined })}
				/></label
			>
			<small
				>Dùng cú pháp như ô tìm kiếm của Gmail: from:, to:, subject:, is:unread, in:sent. Để trống:
				mọi thư đến và đi, trừ thư rác và thùng rác.</small
			>
			<div class="pair">
				<label
					>Số giờ gần đây<input
						data-expression
						value={data.hours ?? '24'}
						on:input={(e) => change({ hours: text(e) })}
					/></label
				>
				<label
					>Tối đa (thư)<input
						type="number"
						min="1"
						max="200"
						value={data.count ?? 50}
						on:change={(e) => change({ count: Math.min(200, number(e, 1)) })}
					/></label
				>
			</div>
			<label class="check"
				><input
					type="checkbox"
					checked={!!data.together}
					on:change={(e) => change({ together: checked(e) })}
				/> Gộp mọi thư vào một mục</label
			>
			<small
				>{data.together
					? 'Luôn trả về một mục gồm found, count và mails, kể cả khi không có thư.'
					: 'Mỗi thư là một mục. Không có thư thì các bước sau không chạy.'} Bước này chỉ đọc, thư vẫn
				ở trạng thái chưa đọc.</small
			>
		{:else}
			<label
				>Người nhận<input
					data-expression
					placeholder="Để trống: gửi cho chính hộp thư này"
					value={data.to ?? ''}
					on:input={(e) => change({ to: text(e) || undefined })}
				/></label
			>
			<label
				>Tiêu đề<input
					data-expression
					value={data.subject ?? ''}
					on:input={(e) => change({ subject: text(e) })}
				/></label
			>
			<label
				>Nội dung<textarea
					data-expression
					rows="7"
					value={data.value ?? ''}
					on:input={(e) => change({ value: text(e) })}
				></textarea></label
			>
			<label class="check"
				><input
					type="checkbox"
					checked={!!data.word}
					on:change={(e) => change({ word: checked(e) })}
				/> Đính kèm bản Word (.docx)</label
			>
			<small
				>Mỗi mục gửi một email. Nội dung viết bằng Markdown. Nhiều người nhận cách nhau bằng dấu
				phẩy.</small
			>
		{/if}
	{:else if data.kind === 'stop'}
		<label
			>Thông báo lỗi<textarea
				data-expression
				rows="3"
				placeholder={'Thiếu mã đơn {{ $json.id }}'}
				value={data.value ?? ''}
				on:input={(e) => change({ value: text(e) })}
			></textarea></label
		>
	{:else if data.kind === 'output'}
		<label
			>Nội dung trả về<textarea
				data-expression
				rows="5"
				placeholder="Để trống: trả về dữ liệu của bước trước"
				value={data.value ?? ''}
				on:input={(e) => change({ value: text(e) || undefined })}
			></textarea></label
		>
	{:else if data.kind === 'note'}
		<label
			>Nội dung<textarea
				rows="6"
				value={data.value ?? ''}
				on:input={(e) => change({ value: text(e) })}
			></textarea></label
		>
	{:else if data.kind === 'skill'}<small>Kỹ năng {data.skill} áp dụng cho bước AI kế tiếp.</small>
	{/if}

	{#if writes}
		{#if preview}<small class="preview" class:bad={preview.error}
				><b>Xem trước với mục đầu tiên</b>{preview.text}</small
			>{/if}
		<div>
			<small
				>{!groups.length
					? 'Chạy bước trước để chọn trường dữ liệu.' +
						(data.kind === 'code'
							? ''
							: ' Có thể gõ {{ $json.trường }}, {{ $node["Tên bước"].json }} hoặc {{ $now }}.')
					: 'Chọn một ô ở trên rồi nhấn trường để chèn:'}</small
			>
			{#each groups as group}
				{#if data.kind !== 'code' || !group.name}
					{#if group.name}<small>{group.name}</small>{/if}
					<div class="fields">
						{#each group.fields as field}
							{@const code = field.replace('$json', 'item')}
							<button
								type="button"
								disabled={!last}
								on:mousedown|preventDefault
								on:click={() =>
									put(data.kind === 'code' ? pythonPath(code) : '{{ ' + field + ' }}')}
								>{data.kind === 'code' ? pythonPath(code) : field}</button
							>
						{/each}
					</div>
				{/if}
			{/each}
		</div>
	{/if}
	{#if fallible}
		<fieldset>
			<legend>Khi bước này lỗi</legend>
			<select
				aria-label="Khi bước này lỗi"
				value={data.onError ?? ''}
				on:change={(e) => change({ onError: (text(e) || undefined) as Step['onError'] })}
			>
				<option value="">Dừng luồng</option>
				{#if !['if', 'switch'].includes(data.kind)}<option value="continue"
						>Đi tiếp với thông tin lỗi</option
					>{/if}
				<option value="branch">Đi theo cổng Lỗi</option>
			</select>
			{#if ['ai', 'http', 'code', 'subflow', 'mail'].includes(data.kind)}
				<div class="pair">
					<label
						>Thử lại (lần)<input
							type="number"
							min="0"
							max="5"
							value={data.retries ?? 0}
							on:change={(e) => change({ retries: Math.min(5, number(e, 0)) || undefined })}
						/></label
					>
					{#if data.retries}<label
							>Cách nhau (giây)<input
								type="number"
								min="0"
								max="60"
								value={data.retryWait ?? 1}
								on:change={(e) => change({ retryWait: Math.min(60, number(e, 0)) })}
							/></label
						>{/if}
				</div>
			{/if}
		</fieldset>
	{/if}
</div>

<style>
	.form {
		display: grid;
		gap: 12px;
		min-width: 0;
	}
	.form :global(label) {
		display: grid;
		gap: 5px;
		font-weight: 600;
		font-size: 13px;
		min-width: 0;
	}
	.form :global(fieldset) {
		display: grid;
		gap: 8px;
		min-width: 0;
		border: 1px solid #8884;
		border-radius: 10px;
		padding: 8px 10px 10px;
	}
	.form :global(legend) {
		font-weight: 600;
		font-size: 13px;
		padding: 0 4px;
	}
	.form :global(:is(input:not([type='checkbox']), select, textarea):not(.schedule *)) {
		width: 100%;
		min-width: 0;
		padding: 8px 10px;
		font-weight: 400;
		border: 1px solid #8886;
		border-radius: 8px;
		background: transparent;
	}
	:global(.dark) .form :global(option) {
		background: #25262f;
	}
	.form :global([data-expression]) {
		font-family: monospace;
	}
	.form :global(label.check) {
		display: flex;
		align-items: center;
		gap: 8px;
		font-weight: 400;
	}
	.form :global(small) {
		opacity: 0.75;
		line-height: 1.5;
		font-size: 12px;
		overflow-wrap: anywhere;
	}
	.form :global(button:not(.schedule *)) {
		padding: 7px 10px;
		border-radius: 8px;
		background: #8461ed20;
	}
	.form :global(:is(button, input, select):disabled) {
		opacity: 0.5;
	}
	.row {
		display: grid;
		grid-template-columns: 96px minmax(0, 1fr);
		gap: 8px;
	}
	.pair {
		display: grid;
		grid-template-columns: 1fr 1fr;
		gap: 8px;
	}
	.form :global(.with) {
		display: grid;
		grid-template-columns: minmax(0, 1fr) auto;
		gap: 8px;
		align-items: end;
	}
	.line {
		display: grid;
		grid-template-columns: minmax(0, 1fr) minmax(0, 1.4fr) auto;
		gap: 6px;
	}
	.form :global(small[role='alert']),
	.form .bad {
		color: #d75249;
		opacity: 1;
	}
	.preview {
		white-space: pre-wrap;
		max-height: 140px;
		overflow: auto;
		border-radius: 8px;
		padding: 8px 10px;
		background: #10b98118;
	}
	.preview b {
		display: block;
	}
	.fields {
		display: flex;
		flex-wrap: wrap;
		gap: 5px;
		margin: 4px 0 8px;
	}
	.form .fields button {
		font: 11px monospace;
		padding: 4px 7px;
		border-radius: 6px;
		overflow-wrap: anywhere;
	}
</style>

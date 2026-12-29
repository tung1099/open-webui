<script lang="ts">
	import trendCode from './trends.ts?raw';
	import { getSkillById } from '$lib/apis/skills';
	import { getAccessToken } from '$lib/stores/session';
	import { localSkill } from './workflow';
	import source from './hanoi-week.ts?raw';
	function downloadSkill() {
		const url = URL.createObjectURL(new Blob([source], { type: 'text/plain;charset=utf-8' }));
		const a = document.createElement('a');
		a.href = url;
		a.download = 'hanoi-week.ts';
		a.click();
		setTimeout(() => URL.revokeObjectURL(url), 30000);
	}

	import { looks } from './canvas';
	import { itemsOf, type Block, type Trace } from './workflow';
	import { sourceUrl } from './hanoi';
	let skillRequest: ReturnType<typeof getSkillById> | undefined;
	let skillKey = '';
	function readSkill(id: string) {
		if (!skillRequest || id !== skillKey) {
			skillKey = id;
			skillRequest = getSkillById(getAccessToken(), encodeURIComponent(id));
		}
		return skillRequest;
	}
	export let path: Block[];
	export let selected: string;
	export let trace: Trace[];
	export let choose: (id: string) => void;
	export let issue: string;
	export let input: string;
	$: node = path.find((n) => n.id === selected);
	$: event = trace.findLast((e) => e.nodeId === selected);
	$: output = event?.output ?? itemsOf(event);
	$: data = node?.data;
</script>

<div class="panel">
	<strong>Thứ tự thực thi</strong>
	{#if issue}<p role="alert">{issue}</p>{:else if !trace.length}<small
			>Xem trước · Chưa gọi API</small
		>{/if}
	{#each path as item, i}
		{@const span = trace.findLast((e) => e.nodeId === item.id)}
		<button class:current={item.id === selected} on:click={() => choose(item.id)}>
			<span class:ok={span?.status === 'success'} class:fail={!!span?.error}
				>{span?.error ? '!' : span?.status === 'running' ? '…' : span ? '✓' : i + 1}</span
			>
			<b>{item.data.label}</b><small
				>{span?.status === 'running'
					? 'Đang chạy'
					: span
						? span.ms + ' ms'
						: item.data.disabled
							? 'Đã tắt'
							: looks[item.data.kind].name}</small
			>
		</button>
	{/each}
	{#if data}
		<h3>{data.label} · {looks[data.kind].name}</h3>
		{#if data.kind === 'input'}<pre>{input || 'Chờ nội dung đầu vào'}</pre>
		{:else if data.kind === 'tool'}<pre>{data.source
					? 'GET ' + sourceUrl(data.source)
					: 'lookup_revenue(month) · Dữ liệu mẫu'}</pre>
		{:else if data.kind === 'skill' && data.skill === 'hanoi-week'}
			<section>
				<strong>Thống kê thời tiết và không khí Hà Nội</strong>
				<small>Skill tích hợp · hanoi-week · Chạy trên trình duyệt</small>
				<details open>
					<summary>Cách tính</summary>
					<p>
						Đối chiếu hai nguồn Open-Meteo theo giờ. Dừng nếu thiếu dữ liệu hoặc lệch mốc thời gian
						trong 7 ngày trọn vẹn (168 giờ, UTC+7).
					</p>
					<ul>
						<li>
							Tính trung bình nhiệt độ, độ ẩm, tốc độ gió, PM2.5 và PM10 theo ngày và cả tuần.
						</li>
						<li>Tính tổng lượng mưa, nhiệt độ thấp nhất và cao nhất.</li>
						<li>Tìm đỉnh US AQI, giờ xuất hiện đầu tiên và số giờ trên 150.</li>
					</ul>
					<p>Trả về bảng 7 ngày, tổng hợp tuần và 4 nhận định để model lựa chọn ở bước Đánh giá.</p>
				</details>
				<details>
					<summary>Xem mã nguồn skill</summary>
					<small>Phiên bản đang cài đặt · TypeScript</small>
					<pre>{source}</pre>
					<button on:click={downloadSkill}>↓ Tải hanoi-week.ts</button>
				</details>
				{#if event}
					{#each trace.filter((t) => t.kind === 'tool' && t.raw !== undefined) as tool}
						<details>
							<summary>Dữ liệu gốc · {tool.label}</summary>
							<pre>{JSON.stringify(tool.raw, null, 2)}</pre>
						</details>
					{/each}
				{/if}
			</section>
		{:else if data.kind === 'skill' && data.skill === 'hanoi-trends'}
			<section>
				<strong>Phân tích thay đổi trong 7 ngày</strong>
				<p>
					So sánh PM2.5 và nhiệt độ ngày cuối với ngày đầu. Đếm số ngày và giờ có US AQI trên 150.
					Tạo chuỗi dữ liệu cho biểu đồ.
				</p>
				<details>
					<summary>Xem mã nguồn skill</summary>
					<pre>{trendCode}</pre>
				</details>
			</section>
		{:else if data.kind === 'skill'}<pre>{data.skill}</pre>
			{#if data.skill && data.skill !== localSkill}<details>
					<summary>Xem SKILL.md hiện tại</summary>
					{#await readSkill(data.skill)}Đang đọc…{:then skill}<pre>{skill?.content ||
								skill?.description ||
								'Không có nội dung.'}</pre>{:catch}<small
							>Không đọc được skill. Kiểm tra quyền và mục Của tôi.</small
						>{/await}
				</details>{/if}
		{:else if data.kind === 'ai'}<pre>{data.model || 'Chưa chọn model'}{'\n'}{data.prompt ||
					'Không có system prompt'}</pre>
		{:else if data.kind !== 'output'}
			<pre>{JSON.stringify(
					{ ...data, kind: undefined, label: undefined, pin: undefined },
					null,
					2
				)}</pre>
		{:else}<small
				>{path.some((n) => n.data.source)
					? 'Tải báo cáo HTML, Word, Excel hoặc PowerPoint từ kết quả đã kiểm tra.'
					: 'Trả lời hội thoại.'}</small
			>{/if}
		{#if event}
			<details open>
				<summary>Đầu vào</summary>
				<pre>{JSON.stringify(event.input ?? event.received, null, 2)}</pre>
			</details>
			{#if output !== undefined}<details open>
					<summary>Đầu ra</summary>
					<pre>{JSON.stringify(output, null, 2)}</pre>
				</details>{/if}
			{#if event.error}<p>{event.error}</p>{/if}
			<details>
				<summary>Trace đầy đủ</summary>
				<pre>{JSON.stringify(event, null, 2)}</pre>
			</details>
		{/if}
	{/if}
</div>

<style>
	section {
		border: 1px solid #8884;
		padding: 12px;
		border-radius: 12px;
		min-width: 0;
		line-height: 1.5;
	}
	section small {
		display: block;
		margin: 4px 0;
	}
	section summary {
		font-weight: 600;
		padding: 6px 0;
	}
	section details {
		border-top: 1px solid #8883;
		margin-top: 8px;
	}
	section ul {
		list-style: disc;
		padding-left: 18px;
		margin: 8px 0;
	}
	section li {
		margin: 4px 0;
	}
	section button {
		background: #8461ed20;
		margin-top: 8px;
	}
	section pre {
		max-height: 390px;
	}

	.panel {
		display: grid;
		gap: 6px;
		min-width: 0;
		grid-template-columns: minmax(0, 1fr);
	}
	button {
		display: flex;
		align-items: center;
		gap: 9px;
		padding: 6px;
		border-radius: 9px;
		text-align: left;
	}
	button:hover,
	.current {
		background: #8461ed20;
	}
	b {
		flex: 1;
		font-weight: 500;
		overflow-wrap: anywhere;
	}
	span {
		border-radius: 50%;
		width: 24px;
		text-align: center;
		line-height: 24px;
		background: #8882;
	}
	.ok {
		background: #18b98122;
		color: #0b9867;
	}
	.fail,
	.panel > p {
		color: #d75249;
	}
	small {
		opacity: 0.75;
	}
	h3 {
		font-weight: 600;
		margin-top: 10px;
	}
	pre {
		background: #8881;
		max-height: 240px;
		overflow: auto;
		white-space: pre-wrap;
		overflow-wrap: anywhere;
		padding: 10px;
		font-size: 12px;
		border-radius: 8px;
	}
	summary {
		cursor: pointer;
		margin: 5px 0;
	}
</style>

<script lang="ts">
	import { parseJSON, toText } from './expression';
	/** The items that entered or left a step, as JSON or as a table. */
	export let items: unknown[];
	let table = false;
	$: values = items.map(parseJSON);
	$: rows = values.every((v) => v && typeof v === 'object' && !Array.isArray(v))
		? (values as Record<string, unknown>[])
		: [];
	$: columns = [...new Set(rows.flatMap((row) => Object.keys(row)))].slice(0, 30);
	const pretty = (value: unknown) =>
		typeof value === 'string' ? value : JSON.stringify(value, null, 2);
</script>

<div class="bar">
	<small>{items.length} mục</small>
	{#if columns.length}<button type="button" on:click={() => (table = !table)}
			>{table ? 'Xem JSON' : 'Xem bảng'}</button
		>{/if}
</div>
{#if table && columns.length}
	<div class="scroll">
		<table>
			<thead
				><tr
					>{#each columns as column}<th>{column}</th>{/each}</tr
				></thead
			>
			<tbody>
				{#each rows.slice(0, 200) as row}<tr
						>{#each columns as column}<td>{toText(row[column])}</td>{/each}</tr
					>{/each}
			</tbody>
		</table>
	</div>
{:else}<pre>{values.length === 1
			? pretty(values[0])
			: JSON.stringify(values.slice(0, 200), null, 2)}</pre>{/if}
{#if items.length > 200}<small>Hiện 200 mục đầu.</small>{/if}

<style>
	.bar {
		display: flex;
		justify-content: space-between;
		align-items: center;
		margin-bottom: 6px;
	}
	small {
		opacity: 0.75;
	}
	button {
		padding: 3px 8px;
		border-radius: 6px;
		font-size: 12px;
		background: #8461ed20;
	}
	pre {
		white-space: pre-wrap;
		overflow-wrap: anywhere;
		font: 12px/1.6 monospace;
	}
	.scroll {
		overflow: auto;
	}
	table {
		font-size: 12px;
		border-collapse: collapse;
	}
	th,
	td {
		border: 1px solid #8884;
		padding: 4px 8px;
		text-align: left;
		vertical-align: top;
		max-width: 260px;
		overflow-wrap: anywhere;
	}
</style>

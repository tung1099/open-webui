<script lang="ts">
	import { onMount } from 'svelte';
	import {
		deleteCredential,
		saveCredential,
		type Credential,
		type CredentialForm
	} from '$lib/apis/workflows';
	import { getAccessToken } from '$lib/stores/session';
	export let credentials: Credential[];
	export let changed: () => Promise<void>;
	export let close: () => void;
	const kinds: Record<Credential['type'], { name: string; key: string; value: string }> = {
		bearer: { name: 'Bearer token', key: '', value: 'Token' },
		header: { name: 'Header riêng', key: 'Tên header', value: 'Giá trị' },
		basic: { name: 'Basic Auth', key: 'Tên đăng nhập', value: 'Mật khẩu' },
		query: { name: 'Tham số URL', key: 'Tên tham số', value: 'Giá trị' },
		gmail: { name: 'Gmail', key: 'Địa chỉ Gmail', value: 'Mật khẩu ứng dụng' }
	};
	let dialog: HTMLDialogElement;
	onMount(() => dialog.showModal());
	const empty = (): CredentialForm => ({
		name: '',
		type: 'bearer',
		domain: '',
		key: '',
		value: ''
	});
	let editing: string | undefined;
	let form: CredentialForm | undefined = credentials.length ? undefined : empty();
	let error = '';
	let busy = false;
	async function attempt(action: () => Promise<unknown>) {
		busy = true;
		error = '';
		try {
			await action();
			await changed();
			form = undefined;
		} catch (e) {
			error = (e as Error).message;
		} finally {
			busy = false;
		}
	}
</script>

<dialog
	bind:this={dialog}
	aria-label="Khóa truy cập"
	on:cancel|preventDefault={close}
	on:click={(e) => e.target === dialog && close()}
>
	<header>
		<strong>Khóa truy cập</strong><button aria-label="Đóng" on:click={close}>✕</button>
	</header>
	<p>
		Khóa được mã hóa trên máy chủ và chỉ gửi tới tên miền bạn chọn. Sau khi lưu, không ai xem lại
		được giá trị, kể cả bạn.
	</p>
	{#if error}<p class="error" role="alert">{error}</p>{/if}
	{#if form}
		<form
			autocomplete="off"
			on:submit|preventDefault={() =>
				attempt(() =>
					saveCredential(
						getAccessToken(),
						{ ...form!, domain: form!.type === 'gmail' ? 'gmail.com' : form!.domain },
						editing
					)
				)}
		>
			<label>Tên gợi nhớ<input required maxlength="100" bind:value={form.name} /></label>
			<label
				>Loại<select bind:value={form.type}
					>{#each Object.entries(kinds) as [key, kind]}<option value={key}>{kind.name}</option
						>{/each}</select
				></label
			>
			{#if form.type === 'gmail'}
				<small
					>Tạo mật khẩu ứng dụng (16 chữ cái) tại <a
						href="https://myaccount.google.com/apppasswords"
						target="_blank"
						rel="noreferrer">myaccount.google.com/apppasswords</a
					>. Tài khoản Google cần bật xác minh hai bước. Không nhập mật khẩu đăng nhập Google.</small
				>
			{:else}<label
					>Tên miền được nhận khóa<input
						required
						placeholder="api.example.com"
						bind:value={form.domain}
					/></label
				>{/if}
			{#if kinds[form.type].key}<label
					>{kinds[form.type].key}<input
						required={!editing || !!form.value}
						bind:value={form.key}
					/></label
				>{/if}
			<label
				>{kinds[form.type].value}<input
					type="password"
					autocomplete="new-password"
					required={!editing}
					placeholder={editing ? 'Để trống để giữ khóa đang lưu' : ''}
					bind:value={form.value}
				/></label
			>
			<footer>
				<button type="button" on:click={() => (form = undefined)}>Hủy</button>
				<button class="primary" disabled={busy}>Lưu khóa</button>
			</footer>
		</form>
	{:else}
		<ul>
			{#each credentials as c (c.id)}
				<li>
					<span><b>{c.name}</b><small>{kinds[c.type].name} · {c.domain}</small></span>
					<button
						on:click={() => {
							editing = c.id;
							form = { name: c.name, type: c.type, domain: c.domain, key: '', value: '' };
						}}>Sửa</button
					>
					<button
						class="error"
						disabled={busy}
						on:click={() => {
							if (confirm('Xóa khóa “' + c.name + '”? Các bước đang dùng khóa này sẽ báo lỗi.'))
								attempt(() => deleteCredential(getAccessToken(), c.id));
						}}>Xóa</button
					>
				</li>
			{:else}<li>Chưa có khóa nào.</li>{/each}
		</ul>
		<button
			class="primary"
			on:click={() => {
				editing = undefined;
				form = empty();
			}}>＋ Thêm khóa</button
		>
	{/if}
</dialog>

<style>
	dialog {
		margin: auto;
		width: min(480px, 94vw);
		max-height: 88vh;
		overflow: auto;
		padding: 18px;
		border-radius: 14px;
		background: #fff;
		color: #24243a;
		font-size: 14px;
	}
	:global(.dark) dialog {
		background: #1d1e26;
		color: #ececf4;
	}
	:global(.dark) option {
		background: #25262f;
	}
	dialog::backdrop {
		background: #0b0b1499;
	}
	header,
	footer,
	li {
		display: flex;
		align-items: center;
		gap: 8px;
	}
	header strong,
	li span {
		flex: 1;
		min-width: 0;
		overflow-wrap: anywhere;
	}
	footer {
		justify-content: flex-end;
	}
	form {
		display: grid;
		gap: 12px;
	}
	label {
		display: grid;
		gap: 5px;
		font-weight: 600;
		font-size: 13px;
	}
	input,
	select {
		padding: 8px 10px;
		border: 1px solid #8886;
		border-radius: 8px;
		background: transparent;
		font-weight: 400;
	}
	p,
	small {
		opacity: 0.75;
		line-height: 1.5;
		margin: 8px 0;
	}
	small {
		display: block;
		margin: 0;
	}
	li {
		padding: 8px 0;
		border-bottom: 1px solid #8883;
	}
	ul {
		margin-bottom: 14px;
	}
	button {
		padding: 7px 12px;
		border-radius: 8px;
		background: #8461ed20;
	}
	.primary {
		background: #6546ce;
		color: #fff;
	}
	.error {
		color: #d75249;
		opacity: 1;
	}
</style>

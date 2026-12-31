import type { Step } from './workflow';

type Settings = NonNullable<Step['mcp']>;
export type McpField = NonNullable<Settings['fields']>[number];
/** What each type of input is called, and the value a trial run starts with. */
export const fieldTypes: Record<McpField['type'], { name: string; sample: unknown }> = {
	text: { name: 'Chữ', sample: '' },
	number: { name: 'Số', sample: 0 },
	flag: { name: 'Có/Không', sample: false }
};
/** The input a call with every field would start the workflow with. */
export const mcpSample = (fields: McpField[]) =>
	JSON.stringify(
		Object.fromEntries(fields.map((f) => [f.name, fieldTypes[f.type].sample])),
		null,
		2
	);

const server = 'agent-workspace';
const pretty = (value: object) => JSON.stringify(value, null, 2);
/** How each app is told about the server. */
export function setups(url: string, key: string) {
	const headers = { Authorization: 'Bearer ' + key };
	// mcp-remote refuses plain HTTP outside this machine unless told otherwise.
	const open = /^http:\/\/(?!localhost[:/]|127\.0\.0\.1[:/])/.test(url) ? ['--allow-http'] : [];
	return [
		{
			app: 'Claude Code',
			note: 'Chạy lệnh này một lần trong terminal:',
			text: `claude mcp add --scope user --transport http ${server} ${url} --header "Authorization: Bearer ${key}"`
		},
		{
			app: 'Cursor',
			note: 'Thêm vào tệp ~/.cursor/mcp.json:',
			text: pretty({ mcpServers: { [server]: { url, headers } } })
		},
		{
			app: 'Claude Desktop',
			note: 'Cần có Node.js. Vào Settings → Developer → Edit Config, thêm đoạn này rồi mở lại ứng dụng:',
			text: pretty({
				mcpServers: {
					[server]: {
						command: 'npx',
						// Some versions break arguments that hold spaces, so the value comes from env.
						args: ['-y', 'mcp-remote', url, '--header', 'Authorization:${AUTH_HEADER}', ...open],
						env: { AUTH_HEADER: 'Bearer ' + key }
					}
				}
			})
		},
		{
			app: 'Ứng dụng khác',
			note: 'Chọn loại “Streamable HTTP” (hoặc “HTTP”), rồi điền địa chỉ và header:',
			text: `${url}\nAuthorization: Bearer ${key}`
		}
	];
}

/** Servers whose tools a workflow can call, as the tool list names them. */
export const isMcpServer = (toolId: string) => toolId.startsWith('server:mcp:');
type Schema = {
	type?: string | string[];
	description?: string;
	default?: unknown;
	enum?: unknown[];
	anyOf?: Schema[];
	properties?: Record<string, Schema>;
	required?: string[];
};
export type McpTool = { name: string; description?: string; parameters: Schema };
export type McpInput = {
	name: string;
	required: boolean;
	hint: string;
	note: string;
	choices: string[];
	/** Whether it takes JSON, which needs room. */
	long: boolean;
};
const typesOf = (schema: Schema): string[] =>
	[schema.type ?? (schema.anyOf ?? []).flatMap(typesOf)].flat().filter((t) => t !== 'null');
/** What a tool asks for, then the `saved` arguments its schema does not have. */
export function inputsOf(tool: McpTool | undefined, saved: string[] = []): McpInput[] {
	const known = tool?.parameters.properties ?? {};
	const properties: Record<string, Schema> = { ...known };
	for (const name of saved.filter((n) => !(n in known)))
		properties[name] = tool
			? { description: 'Công cụ không còn ô này. Xóa nội dung để không gửi nữa.' }
			: {};
	return Object.entries(properties).map(([name, schema]) => {
		const types = typesOf(schema);
		const choices = schema.enum ?? schema.anyOf?.flatMap((s) => s.enum ?? []) ?? [];
		const long = !types.includes('string') && types.some((t) => t === 'array' || t === 'object');
		const kind = long
			? types.includes('array')
				? 'Danh sách JSON: ["a", "b"]'
				: 'JSON: {"a": 1}'
			: types.includes('boolean')
				? 'true hoặc false'
				: types.some((t) => t === 'number' || t === 'integer')
					? 'Số'
					: '';
		const preset = schema.default ?? '';
		return {
			name,
			required: !!tool?.parameters.required?.includes(name),
			hint: [
				kind,
				preset === '' ? '' : 'mặc định ' + (long ? JSON.stringify(preset) : String(preset))
			]
				.filter(Boolean)
				.join(', '),
			note: schema.description ?? '',
			choices: (types.includes('boolean') && !choices.length ? [true, false] : choices).map(String),
			long
		};
	});
}
/** The arguments to keep on choosing a tool. Its only required text starts as the item that arrives. */
export function argumentsFor(tool: McpTool | undefined, old: Record<string, string> = {}) {
	if (!tool) return old;
	const inputs = inputsOf(tool);
	const kept = Object.fromEntries(
		inputs.filter((i) => old[i.name] !== undefined).map((i) => [i.name, old[i.name]])
	);
	const needed = inputs.filter((i) => i.required);
	if (needed.length === 1 && !needed[0].hint && !needed[0].choices.length)
		kept[needed[0].name] ||= '{{ $json }}';
	return kept;
}

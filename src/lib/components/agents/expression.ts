// n8n-style expressions. The server resolves them when a workflow runs; this resolves the same paths
// to preview a field while it is being written. Only paths are read, nothing is evaluated as code.
export type Scope = {
	items: unknown[];
	/** The latest output of each step, by its name. */
	nodes: Map<string, unknown[]>;
};

/** Text that holds a JSON object or list, as that value. */
export function parseJSON(value: unknown): unknown {
	if (typeof value !== 'string' || !/^\s*[{[]/.test(value)) return value;
	try {
		return JSON.parse(value);
	} catch {
		return value;
	}
}
export const toText = (value: unknown) =>
	value === null || value === undefined
		? ''
		: typeof value === 'string'
			? value
			: JSON.stringify(value);

export function resolve(expression: string, { items, nodes }: Scope): unknown {
	const invalid = () => Error('Biểu thức không hợp lệ: {{ ' + expression + ' }}');
	const root = expression.match(/^(?:\$json|\$node\[(["'])(.+?)\1\]\.json|\$items|\$index|\$now)/);
	if (!root) throw invalid();
	const label = root[2];
	if (label !== undefined && !nodes.has(label))
		throw Error('Bước “' + label + '” chưa chạy hoặc không tồn tại.');
	let value: unknown =
		label !== undefined
			? nodes.get(label)![0]
			: { $json: items[0], $items: items, $index: 0, $now: new Date().toISOString() }[root[0]];
	const token = /\.([\p{L}_][\p{L}\p{N}_$-]*)|\[(\d+)\]|\[(["'])(.*?)\3\]/uy;
	token.lastIndex = root[0].length;
	while (token.lastIndex < expression.length) {
		const part = token.exec(expression);
		if (!part) throw invalid();
		value = parseJSON(value);
		const key = part[1] ?? part[2] ?? part[4];
		if (value === null || typeof value !== 'object' || !Object.hasOwn(value, key))
			throw Error('Không có trường “' + key + '” trong {{ ' + expression + ' }}.');
		value = (value as Record<string, unknown>)[key];
	}
	return value;
}
const template = /\{\{\s*(\$[^{}]*?)\s*\}\}/g;
export const hasExpression = (text: string) => text.search(template) >= 0;
export const render = (text: string, scope: Scope) =>
	text.replace(template, (_, expression) => toText(resolve(expression, scope)));

export const operators = {
	contains: 'chứa',
	not_contains: 'không chứa',
	starts: 'bắt đầu bằng',
	ends: 'kết thúc bằng',
	equals: 'bằng',
	not_equals: 'khác',
	gt: 'lớn hơn',
	gte: 'lớn hơn hoặc bằng',
	lt: 'nhỏ hơn',
	lte: 'nhỏ hơn hoặc bằng',
	empty: 'rỗng',
	not_empty: 'không rỗng'
};
export type Operator = keyof typeof operators;
export const isUnary = (op: Operator) => op === 'empty' || op === 'not_empty';

/** Paths into a value, offered as buttons in the node form. */
export function fieldsOf(sample: unknown, root = '$json') {
	const found: string[] = [root];
	const visit = (raw: unknown, path: string, depth: number) => {
		const value = parseJSON(raw);
		if (value === null || typeof value !== 'object' || depth > 2) return;
		for (const [key, child] of Object.entries(value).slice(0, Array.isArray(value) ? 1 : 30)) {
			// Braces or quotes would end the expression early.
			if (/[{}"']/.test(key)) continue;
			const next =
				path +
				(Array.isArray(value)
					? '[' + key + ']'
					: /^[\p{L}_][\p{L}\p{N}_$-]*$/u.test(key)
						? '.' + key
						: '["' + key + '"]');
			found.push(next);
			visit(child, next, depth + 1);
		}
	};
	visit(sample, root, 0);
	return found.slice(0, 40);
}
/** The start of an expression that reads another step, or nothing when its name cannot be written in one. */
export function rootOf(label: string) {
	if (/[{}]/.test(label) || (label.includes('"') && label.includes("'"))) return undefined;
	const quote = label.includes('"') ? "'" : '"';
	return '$node[' + quote + label + quote + '].json';
}
/** Expressions that named a step before it was renamed, under its new name. */
export function rename<T>(value: T, from: string, to: string): T {
	const root = rootOf(to);
	if (!root) return value;
	if (typeof value === 'string')
		return value
			.replaceAll('$node["' + from + '"].json', root)
			.replaceAll("$node['" + from + "'].json", root) as T;
	if (Array.isArray(value)) return value.map((v) => rename(v, from, to)) as T;
	if (value && typeof value === 'object')
		return Object.fromEntries(Object.entries(value).map(([k, v]) => [k, rename(v, from, to)])) as T;
	return value;
}

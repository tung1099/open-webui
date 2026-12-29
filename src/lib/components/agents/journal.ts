import type { Turn } from './workflow';

// Store each run separately, so another tab's completed runs are not overwritten.
export function journal(owner: string, action: 'read' | 'clear' | Turn[]): Promise<Turn[]> {
	return new Promise((resolve, reject) => {
		const req = indexedDB.open('agent-workspace-runs', 1);
		req.onupgradeneeded = () =>
			req.result
				.createObjectStore('turns', { keyPath: ['owner', 'id'] })
				.createIndex('owner', 'owner');
		req.onerror = () => reject(req.error);
		req.onsuccess = () => {
			const db = req.result;
			const tx = db.transaction('turns', action === 'read' ? 'readonly' : 'readwrite');
			const store = tx.objectStore('turns');
			let result: Turn[] = [];
			tx.oncomplete = () => resolve(result);
			tx.onabort = () => reject(tx.error);
			db.close();
			if (Array.isArray(action))
				for (const turn of action) if (!turn.privateRun) store.put({ owner, id: turn.id, turn });
			const read = store.index('owner').getAll(owner);
			read.onsuccess = () => {
				const rows: Turn[] = read.result.map((row) => row.turn);
				rows.sort((a, b) => b.start - a.start);
				if (action !== 'read')
					for (const turn of rows.slice(action === 'clear' ? 0 : 40))
						store.delete([owner, turn.id]);
				result = action === 'clear' ? [] : rows.slice(0, 40);
			};
		};
	});
}

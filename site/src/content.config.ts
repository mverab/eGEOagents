import { defineCollection } from 'astro:content';
import type { Loader } from 'astro/loaders';
import { docsLoader } from '@astrojs/starlight/loaders';
import { docsSchema } from '@astrojs/starlight/schema';

// The free URL audit docs page ships only when the API is live
// (PUBLIC_AUDIT_ENABLED, set in .github/workflows/site.yml; see astro.config.mjs).
const auditEnabled = process.env.PUBLIC_AUDIT_ENABLED === 'true';
const AUDIT_DOCS_IDS = ['docs/url-audit'];

// The hosted app's pricing page and docs page ship only when the app is live
// (PUBLIC_APP_ENABLED, same mechanism; see astro.config.mjs and src/lib/hosted-app.ts).
const appEnabled = process.env.PUBLIC_APP_ENABLED === 'true';
const APP_DOCS_IDS = ['pricing', 'docs/cloud', 'terms', 'privacy', 'compare/ai-visibility-trackers'];

const gatedIds = [...(auditEnabled ? [] : AUDIT_DOCS_IDS), ...(appEnabled ? [] : APP_DOCS_IDS)];

function docsWithoutGatedPages(): Loader {
	const inner = docsLoader();
	return {
		name: 'egeo-docs-loader',
		load: async (context) => {
			await inner.load(context);
			for (const id of gatedIds) context.store.delete(id);
		},
	};
}

export const collections = {
	docs: defineCollection({ loader: docsWithoutGatedPages(), schema: docsSchema() }),
};

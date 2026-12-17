import {
  ai,
  db,
  error,
  isRoleError,
  json,
  requireAuth,
  requireRole,
  roles,
  router,
} from '@appdeploy/sdk';

type Row = Record<string, unknown> & { id: string };
type Customer = Row & { name: string; industry: string; owner: string; summary: string };
type Deal = Row & { customerId: string; customerName: string; name: string; amount: number; stage: string; probability: number; health: number; closeDate: string; owner: string };
type Interaction = Row & { customerId: string; customerName: string; title: string; body: string; channel: string; outcome: string; occurredAt: string };
type Memory = Row & { customerId: string; customerName: string; content: string; kind: string; createdAt: string };

const safe = (value: string) => value.replace(/[^a-zA-Z0-9-]/g, '').slice(0, 70);
const workspaceId = async (userId: string) => {
  const assignment = await roles.get(userId);
  return assignment?.scopes?.[0] || userId;
};
const tables = (workspaceIdValue: string) => {
  const suffix = safe(workspaceIdValue);
  return {
    customers: `dm-customer-${suffix}`,
    deals: `dm-deal-${suffix}`,
    interactions: `dm-interaction-${suffix}`,
    memories: `dm-memory-${suffix}`,
    chats: `dm-chat-${suffix}`,
    system: `dm-system-${suffix}`,
  };
};

const sampleCustomers: Customer[] = [
  { id: 'vela', name: 'Vela Industrial', industry: 'Manufacturing', owner: 'Maya Chen', summary: 'Two-plant forecast pilot. Finance needs nine-month payback; prefers phased pricing and concise recap emails.' },
  { id: 'sable', name: 'Sable Robotics', industry: 'Industrial robotics', owner: 'Maya Chen', summary: 'Plant forecast accuracy initiative. Security review and six-week implementation plan required before pilot.' },
  { id: 'lumen', name: 'Lumen Health', industry: 'Healthcare', owner: 'Andre Lewis', summary: 'Improve one patient-intake workflow. Needs measurable reduction in manual review; avoid broad rollout claims.' },
  { id: 'orbit', name: 'Orbit Retail', industry: 'Retail', owner: 'Jonah Park', summary: 'Successful 12-store pilot. Weekly one-page updates helped secure an expansion conversation.' },
  { id: 'kite', name: 'Kite Analytics', industry: 'Technology', owner: 'Andre Lewis', summary: 'Lost to Nimbus CRM on native Slack integration and discount; integration credibility was the gap.' },
  { id: 'northwind', name: 'Northwind Logistics', industry: 'Logistics', owner: 'Priya Shah', summary: 'Won after a three-week pilot with the economic buyer present and weekly written updates.' },
];

const sampleDeals: Deal[] = [
  { id: 'd-vela', customerId: 'vela', customerName: 'Vela Industrial', name: 'Two-plant forecast pilot', amount: 450000, stage: 'Negotiation', probability: 62, health: 58, closeDate: '2027-02-12', owner: 'Maya Chen' },
  { id: 'd-sable', customerId: 'sable', customerName: 'Sable Robotics', name: 'Plant analytics pilot', amount: 280000, stage: 'Proposal', probability: 68, health: 74, closeDate: '2027-02-28', owner: 'Maya Chen' },
  { id: 'd-lumen', customerId: 'lumen', customerName: 'Lumen Health', name: 'Intake workflow', amount: 190000, stage: 'Evaluation', probability: 35, health: 42, closeDate: '2027-03-18', owner: 'Andre Lewis' },
  { id: 'd-orbit', customerId: 'orbit', customerName: 'Orbit Retail', name: 'Store expansion', amount: 320000, stage: 'Qualified', probability: 72, health: 86, closeDate: '2027-01-30', owner: 'Jonah Park' },
  { id: 'd-kite', customerId: 'kite', customerName: 'Kite Analytics', name: 'Revenue workspace', amount: 160000, stage: 'Closed lost', probability: 0, health: 0, closeDate: '2026-10-03', owner: 'Andre Lewis' },
  { id: 'd-northwind', customerId: 'northwind', customerName: 'Northwind Logistics', name: 'Forecast command center', amount: 240000, stage: 'Closed won', probability: 100, health: 100, closeDate: '2026-06-18', owner: 'Priya Shah' },
];

const sampleInteractions: Interaction[] = [
  { id: 'i-v1', customerId: 'vela', customerName: 'Vela Industrial', title: 'Discovery with Priya Shah', body: 'Priya is the champion. Forecast misses create expedite freight. Budget band is $400k–$500k and decision is needed before March fiscal close. She prefers crisp recap emails. CFO Marcus Hale requires nine-month payback.', channel: 'meeting', outcome: 'held', occurredAt: '2026-11-06T15:00:00.000Z' },
  { id: 'i-v2', customerId: 'vela', customerName: 'Vela Industrial', title: 'IT review with Lena Cho', body: 'IT Director Lena Cho said a previous transformation took 14 months and missed the quarter. Nimbus CRM is the safer incumbent option. She will support a plant-by-plant pilot if SOC 2 and a six-week first plant are in writing.', channel: 'call', outcome: 'held', occurredAt: '2026-11-18T16:00:00.000Z' },
  { id: 'i-v3', customerId: 'vela', customerName: 'Vela Industrial', title: 'Commercial check-in with Priya', body: 'Priya reiterated the nine-month payback requirement, requested phased pricing in a short email, and said Marcus will only join after the pilot economics are clear.', channel: 'call', outcome: 'held', occurredAt: '2026-11-27T16:10:00.000Z' },
  { id: 'i-s1', customerId: 'sable', customerName: 'Sable Robotics', title: 'Technical review with Anika Rao', body: 'Anika asked for a written data-retention answer and a six-week implementation plan. She prefers concise email recaps and wants the next call to include the security lead.', channel: 'call', outcome: 'held', occurredAt: '2026-12-02T17:00:00.000Z' },
  { id: 'i-l1', customerId: 'lumen', customerName: 'Lumen Health', title: 'Intake workflow discovery', body: 'Dr. Helen Cho wants one patient-intake workflow improved. The team needs a measurable reduction in manual review before discussing a rollout. A previous meeting was cancelled and the champion has gone quiet.', channel: 'call', outcome: 'cancelled', occurredAt: '2026-11-20T14:00:00.000Z' },
  { id: 'i-o1', customerId: 'orbit', customerName: 'Orbit Retail', title: 'Pilot success call with Sasha Kim', body: 'The 12-store pilot met the three-week target. Weekly one-page updates helped Sasha secure the next expansion conversation.', channel: 'call', outcome: 'held', occurredAt: '2026-11-16T14:00:00.000Z' },
  { id: 'i-k1', customerId: 'kite', customerName: 'Kite Analytics', title: 'Win-loss debrief with Imani Brooks', body: 'Nimbus CRM won because of native Slack and an 18% discount. The roadmap response did not give the economic buyer a credible integration story.', channel: 'call', outcome: 'held', occurredAt: '2026-10-05T16:00:00.000Z' },
  { id: 'i-n1', customerId: 'northwind', customerName: 'Northwind Logistics', title: 'Pilot close note', body: 'Won after a three-week pilot. The economic buyer attended meeting one. Weekly notes helped the champion retell the value story.', channel: 'call', outcome: 'held', occurredAt: '2026-06-18T15:00:00.000Z' },
];

function factsFrom(body: string) {
  const sentences = body.split(/(?<=[.!?])\s+/).map((part) => part.trim()).filter(Boolean);
  const patterns = [/budget|price|pricing|discount|payback|roi/i, /prefer|prefers|concise|communication|email|whatsapp/i, /competitor|salesforce|hubspot|nimbus|lattice|objection|concern|risk/i, /decision|timeline|close|deadline|quarter|month/i, /commit|will send|follow up|next step|security|pilot/i];
  const matched = patterns.flatMap((pattern) => sentences.filter((sentence) => pattern.test(sentence)));
  const unique = [...new Set(matched.length ? matched : sentences)];
  return unique.slice(0, 3).map((content) => ({ content: content.slice(0, 500), kind: /budget|price|payback|roi/i.test(content) ? 'commercial' : /competitor|objection|concern|risk/i.test(content) ? 'risk' : /prefer|email|whatsapp/i.test(content) ? 'preference' : 'customer fact' }));
}

async function list<T extends Row>(table: string) {
  const page = await db.list<T>(table, { limit: 100 });
  return page.items;
}

async function bootstrap(userId: string) {
  const t = tables(await workspaceId(userId));
  const [seedState] = await db.get<Row>(t.system, ['seed-v1'], { consistent: true });
  if (!seedState) {
    const memories: Memory[] = sampleInteractions.flatMap((interaction) => factsFrom(interaction.body).slice(0, 1).map((fact, index) => ({
      id: `m-${interaction.id}-${index}`,
      customerId: interaction.customerId,
      customerName: interaction.customerName,
      content: fact.content,
      kind: fact.kind,
      createdAt: interaction.occurredAt,
    })));
    try {
      await db.transact([
        db.tx.add(t.customers, sampleCustomers),
        db.tx.add(t.deals, sampleDeals),
        db.tx.add(t.interactions, sampleInteractions),
        db.tx.add(t.memories, memories),
        db.tx.add(t.system, [{ id: 'seed-v1', version: 1, createdAt: new Date().toISOString() }]),
      ]);
    } catch (cause) {
      const [concurrentSeed] = await db.get<Row>(t.system, ['seed-v1'], { consistent: true });
      if (!concurrentSeed) throw cause;
    }
  }
  const [customers, deals, interactions, memories, chats] = await Promise.all([
    list<Customer>(t.customers), list<Deal>(t.deals), list<Interaction>(t.interactions), list<Memory>(t.memories), list<Row>(t.chats),
  ]);
  return { customers, deals, interactions: interactions.sort((a, b) => b.occurredAt.localeCompare(a.occurredAt)), memories: memories.sort((a, b) => b.createdAt.localeCompare(a.createdAt)), chats: chats.sort((a, b) => String(b.createdAt).localeCompare(String(a.createdAt))).slice(0, 40) };
}

function riskFor(deal: Deal, interactions: Interaction[]) {
  const records = interactions.filter((item) => item.customerId === deal.customerId);
  const cancelled = records.filter((item) => item.outcome === 'cancelled').length;
  const noReply = records.filter((item) => item.outcome === 'no_reply').length;
  const competitor = records.some((item) => /competitor|nimbus|lattice/i.test(item.body));
  const latest = records.map((item) => Date.parse(item.occurredAt)).sort((a, b) => b - a)[0];
  const inactiveDays = latest ? Math.max(0, Math.floor((Date.now() - latest) / 86400000)) : 0;
  const score = Math.max(8, Math.min(98, deal.health - cancelled * 12 - noReply * 12 - (inactiveDays > 21 ? 10 : 0)));
  const reasons = [cancelled ? `${cancelled} cancelled meeting${cancelled > 1 ? 's' : ''}` : '', noReply ? `${noReply} unanswered follow-up${noReply > 1 ? 's' : ''}` : '', competitor ? 'Competitor mentioned in account history' : '', inactiveDays > 21 ? `${inactiveDays} days since last interaction` : ''].filter(Boolean);
  const actions = [cancelled ? 'Reconfirm the buyer’s preferred meeting time before sending an invite.' : '', competitor ? 'Share a focused comparison tied to the customer’s buying criteria.' : '', 'Restate the agreed next step and owner in a concise recap.', 'Bring the economic buyer into the next value discussion.'].filter(Boolean).slice(0, 3);
  return { score, level: score < 45 ? 'High' : score < 70 ? 'Medium' : 'Low', reasons: reasons.length ? reasons : ['Recent engagement is steady; keep the next customer commitment on schedule.'], actions };
}

async function assist(userId: string, input: { mode: string; customerId?: string; channel?: string; prompt?: string }) {
  const t = tables(await workspaceId(userId));
  const [customerRows, dealRows, interactionRows, memoryRows] = await Promise.all([
    list<Customer>(t.customers), list<Deal>(t.deals), list<Interaction>(t.interactions), list<Memory>(t.memories),
  ]);
  const customer = customerRows.find((item) => item.id === input.customerId) ?? customerRows[0];
  const deal = dealRows.find((item) => item.customerId === customer.id);
  const interactions = interactionRows.filter((item) => item.customerId === customer.id).sort((a, b) => b.occurredAt.localeCompare(a.occurredAt)).slice(0, 8);
  const memories = memoryRows.filter((item) => item.customerId === customer.id).slice(0, 10);
  const context = [
    `Account: ${customer.name} (${customer.industry}). ${customer.summary}`,
    `Deal: ${deal?.name ?? 'No active deal'}; stage ${deal?.stage ?? 'unknown'}; value ${deal?.amount ?? 0}; owner ${deal?.owner ?? 'unassigned'}.`,
    `Retained customer memories: ${memories.map((item) => item.content).join(' | ') || 'none yet'}`,
    `Recent interaction notes: ${interactions.map((item) => `${item.channel}: ${item.body}`).join(' | ') || 'none yet'}`,
  ].join('\n');
  const tasks: Record<string, string> = {
    meeting: 'Prepare a short meeting brief with what happened before, customer concerns, pending commitments, three talking points, and next actions. Cite only facts in the account context.',
    followup: `Write a personalized ${input.channel ?? 'email'} follow-up for the seller. Keep it concise and honor the customer's communication preferences. Do not invent commitments or claim integrations that are not present.`,
    coach: 'Give three practical coaching observations grounded in this account history. Separate evidence from recommendations.',
    battlecard: 'Create a short competitor battle card grounded in this account history: competitor position, buyer concern, credible differentiators, and a discovery question. Do not invent product capabilities.',
    chat: `Answer the seller's question using the account memories and history below. State when the record does not contain an answer. Question: ${input.prompt ?? ''}`,
    reflect: 'Reflect on this account memory timeline. Summarize learned preferences, unresolved risk, and the best next action. Do not create unsupported facts.',
  };
  let text = '';
  try {
    const generated = await ai.generate({ system: 'You are DealMind AI, a careful revenue intelligence assistant. Ground every statement in supplied business context; distinguish recommendations from recorded facts.', prompt: `${tasks[input.mode] ?? tasks.chat}\n\n${context}`, maxTokens: 650, thinkingMode: 'FAST' });
    text = generated.text.trim();
  } catch (cause) {
    console.warn('DealMind AI generation unavailable', cause);
  }
  if (!text) {
    const primary = memories[0]?.content ?? customer.summary;
    text = input.mode === 'followup'
      ? `Hi there,\n\nThanks for the conversation. I’ve noted that ${primary.toLowerCase()} I’ll send the agreed next step in a concise recap.\n\nBest,\n${deal?.owner ?? 'Your DealMind team'}`
      : `From the account record: ${primary} The next step is to confirm the customer's stated criteria and owner before advancing the deal.`;
  }
  return { text, customer: customer.name, memoriesUsed: memories.length, citations: memories.slice(0, 4).map((item) => item.content), dealId: deal?.id };
}

export const handler = router({
  'GET /api/workspace': [requireAuth(), async (ctx) => json(await bootstrap(ctx.user!.userId))],

  'POST /api/customers': [requireAuth(), async (ctx) => {
    const body = ctx.body as { name?: string; industry?: string; owner?: string; summary?: string; dealName?: string; amount?: number };
    const name = String(body.name ?? '').trim();
    if (!name) return error('Company name is required.', 400);
    const t = tables(await workspaceId(ctx.user!.userId));
    const id = `cus-${crypto.randomUUID()}`;
    const customer: Customer = { id, name: name.slice(0, 120), industry: String(body.industry ?? 'Technology').slice(0, 80), owner: String(body.owner ?? ctx.user!.name ?? 'Workspace member').slice(0, 100), summary: String(body.summary ?? '').slice(0, 1800), createdAt: new Date().toISOString() };
    const deal: Deal = { id: `deal-${crypto.randomUUID()}`, customerId: id, customerName: customer.name, name: String(body.dealName ?? 'New opportunity').slice(0, 120), amount: Math.max(0, Math.min(Number(body.amount) || 0, 1000000000)), stage: 'Discovery', probability: 20, health: 65, closeDate: '', owner: customer.owner };
    const memory: Memory = { id: `mem-${crypto.randomUUID()}`, customerId: id, customerName: name, content: customer.summary || 'New account profile created; no preferences recorded yet.', kind: 'account context', createdAt: new Date().toISOString() };
    await db.transact([db.tx.add(t.customers, [customer]), db.tx.add(t.deals, [deal]), db.tx.add(t.memories, [memory])]);
    return json({ customer, deal }, 201);
  }],

  'POST /api/interactions': [requireAuth(), async (ctx) => {
    const body = ctx.body as { customerId?: string; title?: string; body?: string; channel?: string; outcome?: string };
    const t = tables(await workspaceId(ctx.user!.userId));
    const customer = (await list<Customer>(t.customers)).find((item) => item.id === body.customerId);
    if (!customer) return error('Choose a customer in your workspace.', 404);
    const detail = String(body.body ?? '').trim();
    if (!detail) return error('Interaction notes are required.', 400);
    const occurredAt = new Date().toISOString();
    const interaction: Interaction = { id: `int-${crypto.randomUUID()}`, customerId: customer.id, customerName: customer.name, title: String(body.title ?? 'Customer interaction').slice(0, 160), body: detail.slice(0, 8000), channel: ['call', 'meeting', 'email', 'linkedin', 'whatsapp'].includes(String(body.channel)) ? String(body.channel) : 'meeting', outcome: String(body.outcome ?? 'held'), occurredAt };
    const memories: Memory[] = factsFrom(detail).map((fact, index) => ({ id: `mem-${crypto.randomUUID()}-${index}`, customerId: customer.id, customerName: customer.name, content: fact.content, kind: fact.kind, createdAt: occurredAt, sourceInteractionId: interaction.id }));
    await db.transact([db.tx.add(t.interactions, [interaction]), db.tx.add(t.memories, memories)]);
    return json({ interaction, memoriesAdded: memories.length }, 201);
  }],

  'POST /api/deals/:id/score': [requireAuth(), async (ctx) => {
    const t = tables(await workspaceId(ctx.user!.userId));
    const deal = (await list<Deal>(t.deals)).find((item) => item.id === ctx.params.id);
    if (!deal) return error('Deal not found.', 404);
    const risk = riskFor(deal, await list<Interaction>(t.interactions));
    const updated = { ...deal, health: risk.score, riskLevel: risk.level, riskReasons: risk.reasons, recommendations: risk.actions, scoredAt: new Date().toISOString() };
    const [ok] = await db.update(t.deals, [{ id: deal.id, record: updated }]);
    if (!ok) return error('Could not save the updated deal score.', 503);
    return json({ deal: updated, ...risk });
  }],

  'POST /api/assist': [requireAuth(), async (ctx) => {
    const body = ctx.body as { mode?: string; customerId?: string; channel?: string; prompt?: string };
    if (!body.mode || !['meeting', 'followup', 'coach', 'battlecard', 'chat', 'reflect'].includes(body.mode)) return error('Choose a supported DealMind agent.', 400);
    return json(await assist(ctx.user!.userId, { mode: body.mode, customerId: body.customerId, channel: body.channel, prompt: String(body.prompt ?? '').slice(0, 2000) }));
  }],

  'POST /api/chat': [requireAuth(), async (ctx) => {
    const body = ctx.body as { conversationId?: string; customerId?: string; prompt?: string };
    const prompt = String(body.prompt ?? '').trim();
    if (!prompt) return error('Enter a message first.', 400);
    const conversationId = body.conversationId || `chat-${crypto.randomUUID()}`;
    const t = tables(await workspaceId(ctx.user!.userId));
    const userMessage = { id: `msg-${crypto.randomUUID()}`, conversationId, role: 'user', content: prompt.slice(0, 2000), customerId: body.customerId ?? '', createdAt: new Date().toISOString() };
    await db.add(t.chats, [userMessage]);
    const reply = await assist(ctx.user!.userId, { mode: 'chat', customerId: body.customerId, prompt });
    const assistantMessage = { id: `msg-${crypto.randomUUID()}`, conversationId, role: 'assistant', content: reply.text, customerId: body.customerId ?? '', citations: reply.citations, createdAt: new Date().toISOString() };
    await db.add(t.chats, [assistantMessage]);
    return json({ conversationId, userMessage, assistantMessage, memoriesUsed: reply.memoriesUsed });
  }],

  'GET /api/team': [requireAuth(), requireRole('admin'), async () => json(await roles.list())],
  'POST /api/team/join': [requireAuth(), async (ctx) => {
    const body = ctx.body as { code?: string };
    if (!body.code) return error('The team invite code is missing or expired.', 400);
    try {
      const assignment = await roles.acceptInvite({ code: body.code });
      return json({ joined: true, assignment });
    } catch (cause) {
      if (isRoleError(cause)) return error(cause.code, 400);
      throw cause;
    }
  }],
  'POST /api/team/invite': [requireAuth(), requireRole('admin'), async (ctx) => {
    const body = ctx.body as { email?: string; role?: string };
    const email = String(body.email ?? '').trim().toLowerCase();
    const role = body.role === 'admin' ? 'admin' : 'staff';
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) return error('Enter a valid teammate email address.', 400);
    try {
      const invite = await roles.invite({ email, role, scopes: [await workspaceId(ctx.user!.userId)], joinPath: '#/join' });
      return json({ emailed: invite.emailed, joinUrl: invite.emailed ? null : invite.joinUrl, role });
    } catch (cause) {
      if (isRoleError(cause)) return error(cause.code, 403);
      throw cause;
    }
  }],
});

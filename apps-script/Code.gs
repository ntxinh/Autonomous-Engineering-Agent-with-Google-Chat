/**
 * Autonomous Engineering Agent — Google Chat bot + relay
 *
 * Responsibilities:
 *   1. Receive Chat events (slash commands, @mentions, replies)
 *   2. Forward /start commands to the on-prem agent server
 *   3. Accept HTTP POSTs from the agent server to:
 *        - post a question into the originating thread
 *        - mark a job as finished with PR link
 *   4. Capture user replies and stash them in PropertiesService,
 *      keyed by jobId, so the server can poll them.
 *
 * All inbound HTTP from the server is authenticated with a shared secret.
 */

const PROPS = PropertiesService.getScriptProperties();
// Set these once in Project Settings → Script properties:
//   AGENT_SERVER_URL      e.g. https://agent.your-domain.com
//   AGENT_SHARED_SECRET   same value as on the server
//   REPLY_TTL_SECONDS     e.g. 7200

// ─── Chat event handlers (Chat app → Apps Script) ────────────────────────

function onMessage(event) {
  const text = (event.message.text || '').trim();
  const space = event.space.name;          // spaces/AAAA
  const thread = event.message.thread.name; // spaces/AAAA/threads/BBBB
  const user = event.user.displayName;

  // Slash command from Chat configuration (commandId 1 = /start)
  const slash = event.message.slashCommand;
  if (slash && slash.commandId === '1') {
    return handleStart_(text, space, thread, user);
  }

  // Plain @mention with "start ABC-123 [target]" also works
  const m = text.match(/\bstart\s+([A-Z][A-Z0-9]+-\d+)(?:\s+(backend|frontend|both|auto))?\b/i);
  if (m) {
    const cmd = '/start ' + m[1] + (m[2] ? ' ' + m[2] : '');
    return handleStart_(cmd, space, thread, user);
  }

  // Reply inside an active job thread → stash for the server to pick up
  const jobId = lookupJobByThread_(thread);
  if (jobId) {
    stashReply_(jobId, stripBotMention_(text), user);
    return {}; // ack silently; the visible reply stays in the thread
  }

  return reply_('Send `/start ABC-123` to kick off a job, or reply inside a job thread.');
}

function onAddToSpace(event) {
  return reply_('Hi! I\'m the engineering agent. Use `/start ABC-123` to begin.');
}

function onRemoveFromSpace(event) {}

// ─── /start handler ──────────────────────────────────────────────────────

function handleStart_(text, space, thread, user) {
  // Accept: "/start ABC-123", "/start ABC-123 backend", "/start ABC-123 both"
  const m = text.match(/\/start\s+([A-Z][A-Z0-9]+-\d+)(?:\s+(backend|frontend|both|auto))?/i);
  if (!m) return reply_('Usage: `/start ABC-123 [backend|frontend|both]` (default: auto-detect)');
  const ticket = m[1].toUpperCase();
  const target = (m[2] || 'auto').toLowerCase();

  const jobId = Utilities.getUuid();
  // Remember this thread so future replies can be stashed under jobId
  PROPS.setProperty('thread:' + thread, jobId);
  PROPS.setProperty('job:' + jobId, JSON.stringify({
    ticket, target, space, thread, user, createdAt: Date.now(),
  }));

  const resp = postToServer_('/jobs', {
    jobId, ticket, target, space, thread, requestedBy: user,
  });

  if (!resp.ok) {
    return reply_('Failed to reach agent server: ' + resp.error);
  }
  return reply_(`🚀 Started job \`${jobId.slice(0, 8)}\` for *${ticket}* (target: *${target}*). I\'ll post updates here.`);
}

// ─── Inbound HTTP from the agent server ──────────────────────────────────
// Server calls POST /exec with JSON { action, ... } and header X-Agent-Secret

function doPost(e) {
  const secret = (e.parameter && e.parameter.secret) ||
                 (e.postData && tryHeaderSecret_(e));
  // Apps Script web apps strip custom headers, so we accept the secret as
  // a query string parameter ?secret=... (sent over HTTPS, fine for this use).
  if (secret !== PROPS.getProperty('AGENT_SHARED_SECRET')) {
    return json_({ error: 'unauthorized' }, 401);
  }

  const body = JSON.parse(e.postData.contents);
  switch (body.action) {
    case 'post':       return json_(postToThread_(body));
    case 'ask':        return json_(askInThread_(body));
    case 'pollReply':  return json_(pollReply_(body));
    case 'finish':     return json_(finishJob_(body));
    default:           return json_({ error: 'unknown action' }, 400);
  }
}

function tryHeaderSecret_(e) {
  // Placeholder — Apps Script doesn't expose headers reliably.
  return null;
}

function postToThread_({ space, thread, text }) {
  const url = `https://chat.googleapis.com/v1/${space}/messages?messageReplyOption=REPLY_MESSAGE_FALLBACK_TO_NEW_THREAD&threadKey=${encodeURIComponent(thread)}`;
  // Use Advanced Chat service via UrlFetch with OAuth (script must have chat.bot scope)
  const token = ScriptApp.getOAuthToken();
  const res = UrlFetchApp.fetch(url, {
    method: 'post',
    contentType: 'application/json',
    headers: { Authorization: 'Bearer ' + token },
    muteHttpExceptions: true,
    payload: JSON.stringify({ text, thread: { name: thread } }),
  });
  return { status: res.getResponseCode() };
}

function askInThread_({ jobId, space, thread, question }) {
  // Marker line lets humans see this is a blocking question
  const text = `🟡 *Question from agent* (job \`${jobId.slice(0,8)}\`):\n${question}\n_Reply in this thread to answer._`;
  // Clear any previous reply so we wait for a fresh one
  PROPS.deleteProperty('reply:' + jobId);
  return postToThread_({ space, thread, text });
}

function pollReply_({ jobId }) {
  const raw = PROPS.getProperty('reply:' + jobId);
  if (!raw) return { hasReply: false };
  const data = JSON.parse(raw);
  // Optional: TTL check
  const ttl = parseInt(PROPS.getProperty('REPLY_TTL_SECONDS') || '7200', 10);
  if ((Date.now() - data.at) / 1000 > ttl) {
    PROPS.deleteProperty('reply:' + jobId);
    return { hasReply: false, expired: true };
  }
  // Consume so the next poll doesn't return the same reply
  PROPS.deleteProperty('reply:' + jobId);
  return { hasReply: true, reply: data.text, from: data.from };
}

function finishJob_({ jobId, space, thread, status, prUrl, summary }) {
  const icons = { success: '✅', partial: '🟧', failed: '❌' };
  const icon = icons[status] || '⚠️';
  const lines = [`${icon} *Job \`${jobId.slice(0,8)}\` ${status}*`];
  if (prUrl) lines.push(`PR: ${prUrl}`);
  if (summary) lines.push(summary);
  postToThread_({ space, thread, text: lines.join('\n') });

  // Cleanup
  PROPS.deleteProperty('job:' + jobId);
  PROPS.deleteProperty('reply:' + jobId);
  // Note: thread:<thread> mapping kept so later replies in same thread still route
  // to the job context (useful for post-PR follow-ups). Delete if you prefer strict cleanup.
  return { ok: true };
}

// ─── Helpers ─────────────────────────────────────────────────────────────

function lookupJobByThread_(thread) {
  return PROPS.getProperty('thread:' + thread);
}

function stashReply_(jobId, text, from) {
  PROPS.setProperty('reply:' + jobId, JSON.stringify({
    text, from, at: Date.now(),
  }));
}

function stripBotMention_(text) {
  // Remove leading "@AgentBot " if present
  return text.replace(/^@?\S+\s+/, '').trim() || text;
}

function postToServer_(path, body) {
  const base = PROPS.getProperty('AGENT_SERVER_URL');
  const secret = PROPS.getProperty('AGENT_SHARED_SECRET');
  try {
    const res = UrlFetchApp.fetch(base + path + '?secret=' + encodeURIComponent(secret), {
      method: 'post',
      contentType: 'application/json',
      muteHttpExceptions: true,
      payload: JSON.stringify(body),
    });
    const code = res.getResponseCode();
    return { ok: code >= 200 && code < 300, status: code, body: res.getContentText() };
  } catch (err) {
    return { ok: false, error: String(err) };
  }
}

function reply_(text) { return { text }; }
function json_(obj, status) {
  return ContentService.createTextOutput(JSON.stringify(obj))
    .setMimeType(ContentService.MimeType.JSON);
}

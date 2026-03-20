/**
 * API Worker - Provides REST API for querying emails
 *
 * Endpoints:
 * - GET / - Root info
 * - GET /api/email - Query email by address or prefix
 * - GET /api/wait/{prefix} - Wait for email (long polling)
 * - GET /api/emails - List recent emails
 * - DELETE /api/cleanup - Clean old emails
 */

const CORS_HEADERS = {
  'Access-Control-Allow-Origin': '*',
  'Access-Control-Allow-Methods': 'GET, POST, DELETE, OPTIONS',
  'Access-Control-Allow-Headers': 'Content-Type, Authorization',
};

function jsonResponse(data, status = 200) {
  return new Response(JSON.stringify(data), {
    status,
    headers: {
      'Content-Type': 'application/json',
      ...CORS_HEADERS,
    },
  });
}

function parseQueryParams(url) {
  const params = {};
  const searchParams = new URL(url).searchParams;
  for (const [key, value] of searchParams) {
    params[key] = value;
  }
  return params;
}

async function handleRoot(env) {
  return jsonResponse({
    service: 'Cloudflare Emailess API',
    version: '1.0.0',
    domain: env.DOMAIN || 'unknown',
  });
}

async function handleGetEmail(request, env) {
  const params = parseQueryParams(request.url);
  const email = params.email;
  const prefix = params.prefix;
  const domain = params.domain;
  const markVerified = params.mark_verified === 'true';

  if (!email && !prefix) {
    return jsonResponse({
      success: false,
      message: "Either 'email' or 'prefix' parameter is required",
    }, 400);
  }

  try {
    let result;

    if (email) {
      result = await env.DB.prepare(`
        SELECT id, email, prefix, domain, sender, subject,
               verification_code, status, created_at, verified_at
        FROM emails
        WHERE email = ?
        ORDER BY created_at DESC
        LIMIT 1
      `).bind(email.toLowerCase()).first();
    } else {
      const queryDomain = domain || env.DOMAIN;
      result = await env.DB.prepare(`
        SELECT id, email, prefix, domain, sender, subject,
               verification_code, status, created_at, verified_at
        FROM emails
        WHERE prefix = ? AND domain = ?
        ORDER BY created_at DESC
        LIMIT 1
      `).bind(prefix.toLowerCase(), queryDomain.toLowerCase()).first();
    }

    if (!result) {
      return jsonResponse({
        success: false,
        message: 'No email found',
      });
    }

    // Mark as verified if requested
    if (markVerified) {
      await env.DB.prepare(`
        UPDATE emails SET status = 'verified', verified_at = datetime('now')
        WHERE id = ?
      `).bind(result.id).run();
    }

    return jsonResponse({
      success: true,
      email: result.email,
      verification_code: result.verification_code,
      subject: result.subject,
      sender: result.sender,
      created_at: result.created_at,
    });

  } catch (e) {
    console.error('Database error:', e);
    return jsonResponse({
      success: false,
      message: `Database error: ${e.message}`,
    }, 500);
  }
}

async function handleWaitForEmail(prefix, request, env) {
  const params = parseQueryParams(request.url);
  const domain = params.domain || env.DOMAIN;
  const timeout = Math.min(parseInt(params.timeout) || 60, 25); // Max 25 seconds

  for (let i = 0; i < timeout; i++) {
    try {
      const result = await env.DB.prepare(`
        SELECT email, verification_code, subject, sender, created_at
        FROM emails
        WHERE prefix = ? AND domain = ?
        ORDER BY created_at DESC
        LIMIT 1
      `).bind(prefix.toLowerCase(), domain.toLowerCase()).first();

      if (result) {
        return jsonResponse({
          success: true,
          email: result.email,
          verification_code: result.verification_code,
          subject: result.subject,
          sender: result.sender,
          created_at: result.created_at,
        });
      }
    } catch (e) {
      console.error('Query error:', e);
    }

    // Wait 1 second
    await new Promise(resolve => setTimeout(resolve, 1000));
  }

  return jsonResponse({
    success: false,
    message: `Timeout: No email received within ${timeout} seconds`,
  });
}

async function handleListEmails(request, env) {
  const params = parseQueryParams(request.url);
  const limit = Math.min(parseInt(params.limit) || 20, 100);

  try {
    const results = await env.DB.prepare(`
      SELECT email, sender, subject, verification_code, status, created_at
      FROM emails
      ORDER BY created_at DESC
      LIMIT ?
    `).bind(limit).all();

    return jsonResponse({
      count: results.results ? results.results.length : 0,
      emails: results.results || [],
    });
  } catch (e) {
    return jsonResponse({ error: e.message }, 500);
  }
}

async function handleCleanup(request, env) {
  const params = parseQueryParams(request.url);
  const hours = parseInt(params.hours) || 24;

  try {
    await env.DB.prepare(`
      DELETE FROM emails
      WHERE created_at < datetime('now', ?)
    `).bind(`-${hours} hours`).run();

    return jsonResponse({
      success: true,
      message: `Cleaned up emails older than ${hours} hours`,
    });
  } catch (e) {
    return jsonResponse({ error: e.message }, 500);
  }
}

export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url);
    const path = url.pathname;

    // Handle CORS preflight
    if (request.method === 'OPTIONS') {
      return new Response(null, { headers: CORS_HEADERS });
    }

    // Route requests
    if (path === '/' || path === '') {
      return handleRoot(env);
    }

    if (path === '/api/email') {
      return handleGetEmail(request, env);
    }

    if (path.startsWith('/api/wait/')) {
      const prefix = path.split('/api/wait/')[1];
      return handleWaitForEmail(prefix, request, env);
    }

    if (path === '/api/emails') {
      return handleListEmails(request, env);
    }

    if (path === '/api/cleanup') {
      return handleCleanup(request, env);
    }

    return jsonResponse({ error: 'Not found' }, 404);
  },
};

'use strict';

// Smoke tests against the public GitHub Pages URLs, not a substitute for end-to-end
// coverage, physical-device testing, or an accessibility/security audit.
const fs = require('node:fs/promises');

const ORIGIN = 'https://gsasr.github.io';
const IDS = Object.freeze({
  forecasting: 'workforce-planning-forecasting-lab',
  simulator: 'human-capital-business-simulator',
  presence: 'digital-presence-audit-agent',
});
const VIEWS = Object.freeze({
  desktop: { viewport: { width: 1440, height: 900 } },
  mobile: {
    viewport: { width: 390, height: 844 }, deviceScaleFactor: 2,
    isMobile: true, hasTouch: true,
    userAgent: 'Mozilla/5.0 (Linux; Android 13; Pixel 7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36',
  },
});
const CHECKS = ['render', 'viewport', 'pageerrors', 'accessibility-basics'];
const KIND = 'browser_smoke';
const assert = (condition, message) => { if (!condition) throw new Error(message); };

function publicUrl(value) {
  try {
    const url = new URL(value);
    return url.origin === ORIGIN && !url.username && !url.password && !url.search && !url.hash
      ? url.href : null;
  } catch { return null; }
}

function keys(projectId) {
  return Object.values(IDS).includes(projectId) ? [...CHECKS, 'interaction'] : CHECKS;
}

function row(view, test, status, detail, url) {
  return { id: `${view}-${test}`, kind: KIND, status, detail, url };
}

function allRows(project, status, detail) {
  return {
    id: project.id,
    checks: Object.keys(VIEWS).flatMap(view => keys(project.id)
      .map(test => row(view, test, status, detail, publicUrl(project.url)))),
  };
}

function oneLine(error) {
  return String(error?.message ?? error).split(/\r?\n/, 1)[0].slice(0, 220);
}

function isTimeout(error) {
  return error?.name === 'TimeoutError' || /Timeout \d+ms exceeded/i.test(String(error?.message));
}

function startupLimit(error) {
  const message = oneLine(error);
  if (error?.code === 'MODULE_NOT_FOUND' || /Cannot find module.*playwright/i.test(message))
    return 'Pacote Playwright ausente.';
  if (/Executable doesn't exist|executable not found|browser.*not installed/i.test(message))
    return 'Binário Chromium do Playwright ausente.';
  if (/ER(OFS|ACCES)|read-only file system/i.test(message))
    return 'Sem permissão para criar os arquivos temporários do navegador.';
  if (/host system is missing dependencies|error while loading shared libraries/i.test(message))
    return 'Dependências do sistema para o Chromium ausentes.';
  return isTimeout(error) ? 'Chromium não iniciou no tempo limite.' : 'Processo Chromium não iniciou.';
}

// Trigger only synthetic, in-browser exports; cap and discard the temporary file.
async function readExport(page, element, extension) {
  const [download] = await Promise.all([
    page.waitForEvent('download', { timeout: 4000 }),
    element.click(),
  ]);
  try {
    assert(download.suggestedFilename().endsWith(extension), 'Extensão do arquivo exportado incorreta.');
    const path = await download.path();
    const { size } = await fs.stat(path);
    assert(size > 0 && size <= 1024 * 1024, 'Arquivo exportado vazio ou acima do limite do ensaio.');
    return await fs.readFile(path, 'utf8');
  } finally { await download.delete().catch(() => {}); }
}

async function forecasting(page) {
  await page.locator('#case option').filter({ hasText: 'Déficit futuro' }).waitFor({ state: 'attached' });
  await page.locator('#case').selectOption({ label: 'Déficit futuro' });
  const read = () => page.evaluate(() => ({
    unit: document.querySelector('#unit').value,
    horizon: document.querySelector('#horizon').value,
    demand: document.querySelector('#scenario-demand').value,
    absence: document.querySelector('#scenario-absence').value,
    cards: Array.from(document.querySelectorAll('#cards strong'), el => el.textContent),
    months: document.querySelectorAll('#capacity-table tbody tr').length,
  }));
  const active = await read();
  assert(active.unit === 'Campinas' && active.horizon === '6' && active.demand === '25'
    && active.absence === '7' && active.months === 6, 'Premissas ou tabela do caso Campinas não conferem.');
  await page.getByRole('button', { name: 'Restaurar cenário base' }).click();
  const reset = await read();
  assert(reset.demand === '0' && reset.absence === '0' && active.cards.length >= 5
    && active.cards[1] !== reset.cards[1] && active.cards[4] !== reset.cards[4],
  'Restaurar não alterou FTE e custo nem zerou as premissas.');
  return 'Campinas: +25% de demanda, +7 p.p. de absenteísmo, seis meses; FTE e custo mudaram e o cenário-base foi restaurado.';
}

async function simulator(page) {
  await page.locator('#kpis strong').first().waitFor();
  const original = await page.locator('#kpis strong').allTextContents();
  await page.locator('#market').selectOption('up');
  const revised = await page.locator('#kpis strong').allTextContents();
  assert(original.length >= 3 && revised.length === original.length
    && revised.some((value, index) => value !== original[index]), 'Mudança de cenário não recalculou os indicadores.');
  await page.locator('#timeline summary').click();
  const csv = await readExport(page, page.locator('#export'), '.csv');
  const [header, ...rows] = csv.trim().split(/\r?\n/).map(line => line.split(','));
  const cases = new Set(rows.map(line => line[2]));
  assert(header.slice(0, 3).join(',') === 'model,market,case' && rows.length > 1
    && rows.every(line => line[1] === 'up' && line.length === header.length) && cases.has('plan') && cases.has('base'),
  'CSV não contém os cenários recalculados e as colunas esperadas.');
  return 'A condição de mercado recalculou os indicadores; o CSV contém a base e o plano do novo cenário.';
}

async function presence(page) {
  await page.locator('#compare-choices input[type="checkbox"]').first().waitFor();
  const scenarios = page.locator('#compare-choices input[type="checkbox"]');
  const count = await scenarios.count();
  assert(count >= 2, 'Comparador não oferece dois cenários.');
  for (let i = 0; i < count; ++i) {
    if (await scenarios.nth(i).isChecked()) await scenarios.nth(i).uncheck();
  }
  await scenarios.nth(0).check();
  await scenarios.nth(1).check();
  assert(await page.locator('#compare-region').isVisible()
    && await page.locator('#compare-table thead th').count() === 3
    && await page.locator('#compare-table tbody tr').count() >= 2,
  'Comparador não renderizou os dois cenários e suas dimensões.');
  const json = JSON.parse(await readExport(page, page.locator('#download'), '.json'));
  assert(json.schema === 'digital-presence-audit/v1' && json.example_mode === true
    && typeof json.active_case?.id === 'string' && json.comparison?.length === 2,
  'JSON de exemplo não contém o identificador, o caso ativo e os dois comparados.');
  return 'Dois exemplos comparados no navegador; o JSON exportado preservou o modo de exemplo e os dois casos.';
}

const interactions = {
  [IDS.forecasting]: forecasting, [IDS.simulator]: simulator, [IDS.presence]: presence,
};

async function inspect(page) {
  return page.evaluate(() => {
    const visible = node => {
      const style = getComputedStyle(node);
      return !node.hidden && node.getClientRects().length > 0 && style.visibility === 'visible';
    };
    const named = node => Array.from(node.labels ?? []).some(label => label.textContent.trim())
      || Boolean(node.getAttribute('aria-label')?.trim())
      || Boolean(node.getAttribute('aria-labelledby')?.trim().split(/\s+/)
        .some(id => document.getElementById(id)?.textContent?.trim()))
      || (node.matches('button, [type="submit"], [type="reset"], [type="button"]')
        && Boolean((node.textContent || node.value || '').trim()))
      || Boolean(node.getAttribute('title')?.trim());
    const controls = [...document.querySelectorAll('input:not([type="hidden"]), select, textarea, button')]
      .filter(visible);
    return {
      title: document.title.trim(),
      heading: [...document.querySelectorAll('h1')].some(node => visible(node) && node.textContent.trim()),
      body: document.body?.innerText?.trim().length ?? 0,
      width: document.documentElement.clientWidth,
      scroll: Math.max(document.documentElement.scrollWidth, document.body?.scrollWidth ?? 0),
      lang: Boolean(document.documentElement.lang.trim()),
      unnamed: controls.filter(node => !named(node)).length,
    };
  });
}

async function visit(browser, project, view, settings) {
  const url = publicUrl(project.url);
  if (!url) return keys(project.id).map(test =>
    row(view, test, 'not_run', 'URL não permitida: exige HTTPS no domínio público aprovado, sem credenciais ou parâmetros.', null));
  const tests = keys(project.id);
  let context;
  let stage = 'browser';
  try {
    context = await browser.newContext({
      ...settings, locale: 'pt-BR', acceptDownloads: Boolean(interactions[project.id]),
    });
    const page = await context.newPage();
    page.setDefaultTimeout(3000);
    let pageErrors = 0;
    page.on('pageerror', () => { pageErrors += 1; });
    // A cross-origin top-level redirect is not an invitation to audit another site.
    await context.route('**/*', route => {
      const request = route.request();
      if (!request.isNavigationRequest() || /^https:\/\/gsasr\.github\.io(?:\/|$)/.test(request.url()))
        return route.continue();
      let frame;
      try { frame = request.frame(); } catch { /* an initial navigation can lack a frame */ }
      return !frame || frame === page.mainFrame()
        ? route.abort('blockedbyclient') : route.continue();
    });
    stage = 'navigation';
    const response = await page.goto(url, { waitUntil: 'domcontentloaded', timeout: 12000 });
    const code = response?.status();
    const resolvedUrl = publicUrl(page.url()) ?? url;
    if (!code || code < 200 || code >= 300) {
      const status = code === 404 || code === 410 ? 'fail' : 'unavailable';
      return tests.map(test => row(view, test, test === 'render' ? status : 'not_run',
        test === 'render' ? `Navegação pública: ${code ? `HTTP ${code}` : 'sem resposta HTTP verificável'}.`
          : 'Não executado porque a navegação não retornou uma página válida.', resolvedUrl));
    }
    stage = 'render';
    await page.waitForLoadState('load', { timeout: 1000 }).catch(() => {});
    await page.locator('h1:visible').first().waitFor({ timeout: 2500 }).catch(() => {});
    const visible = await inspect(page);
    const rendered = Boolean(visible.title && visible.heading && visible.body >= 40);
    const widthOK = visible.width > 0 && visible.scroll <= visible.width + 2
      && (view !== 'mobile' || visible.width === settings.viewport.width);
    const basicsOK = visible.heading && visible.lang && visible.unnamed === 0;
    const result = [
      row(view, 'render', rendered ? 'pass' : 'fail',
        rendered ? `HTTP ${code}; conteúdo, título e H1 visível, sem login.` : 'Título, H1 visível ou conteúdo básico não confirmado.', resolvedUrl),
      row(view, 'viewport', widthOK ? 'pass' : 'fail',
        `Chromium ${view === 'mobile' ? 'com celular emulado (390 × 844)' : 'desktop'}: viewport ${visible.width}px e largura de rolagem ${visible.scroll}px.`, resolvedUrl),
      row(view, 'accessibility-basics', basicsOK ? 'pass' : 'fail',
        `H1: ${visible.heading ? 'sim' : 'não'}; idioma: ${visible.lang ? 'sim' : 'não'}; controles visíveis sem rótulo detectável: ${visible.unnamed}. Checagem HTML básica, não certificação.`, resolvedUrl),
    ];
    const interaction = interactions[project.id];
    if (interaction) {
      if (!rendered) result.push(row(view, 'interaction', 'not_run', 'Não executado porque a renderização não foi confirmada.', resolvedUrl));
      else {
        try { result.push(row(view, 'interaction', 'pass', await interaction(page), resolvedUrl)); }
        catch (error) {
          result.push(row(view, 'interaction', 'fail',
            isTimeout(error) ? 'Controle ou resultado esperado não apareceu no tempo do ensaio.' : oneLine(error), resolvedUrl));
        }
      }
    }
    result.push(row(view, 'pageerrors', pageErrors === 0 ? 'pass' : 'fail',
      `${pageErrors} exceção(ões) JavaScript não tratada(s) observada(s) durante este ensaio; não cobre código não exercitado.`, resolvedUrl));
    return result;
  } catch (error) {
    const blocked = stage === 'browser' || stage === 'navigation'
      || /closed|net::|navigation|target crashed/i.test(oneLine(error));
    return tests.map(test => row(view, test, test === 'render' ? (blocked ? 'unavailable' : 'fail') : 'not_run',
      test === 'render' ? `Etapa ${stage}: ${oneLine(error)}` : 'Não executado após a interrupção do navegador.', url));
  } finally { await context?.close().catch(() => {}); }
}

async function run(projects) {
  let browser;
  try {
    const { chromium } = require('playwright');
    browser = await chromium.launch({ headless: true, timeout: 15000 });
  } catch (error) {
    return projects.map(project => allRows(project, 'not_run', startupLimit(error)));
  }
  try {
    const jobs = projects.flatMap((project, index) => Object.entries(VIEWS)
      .map(([view, settings]) => ({ project, index, view, settings })));
    const grouped = projects.map(project => ({ id: project.id, checks: [] }));
    // Two isolated visits at a time; no refresh loops or endpoint crawls.
    for (let offset = 0; offset < jobs.length; offset += 2) {
      const group = jobs.slice(offset, offset + 2);
      const reports = await Promise.all(group.map(job => visit(browser, job.project, job.view, job.settings)));
      group.forEach((job, index) => grouped[job.index].checks.push(...reports[index]));
    }
    return grouped;
  } finally { await browser.close().catch(() => {}); }
}

async function main(args) {
  const index = name => {
    const i = args.indexOf(name);
    assert(i >= 0 && args[i + 1] && !args[i + 1].startsWith('--'), `Informe ${name} <arquivo>.`);
    return args[i + 1];
  };
  const input = index('--catalog'), output = index('--out');
  const { projects } = JSON.parse(await fs.readFile(input, 'utf8'));
  assert(Array.isArray(projects) && projects.length > 0 && projects.length <= 20
    && projects.every(p => p && typeof p.id === 'string' && typeof p.url === 'string')
    && new Set(projects.map(p => p.id)).size === projects.length, 'Catálogo sem projetos válidos ou com IDs repetidos.');
  await fs.writeFile(output, JSON.stringify({ projects: await run(projects) }, null, 2) + '\n', 'utf8');
}

if (require.main === module) main(process.argv.slice(2)).catch(error => {
  console.error(oneLine(error));
  process.exitCode = 1;
});
module.exports = { run, publicUrl };

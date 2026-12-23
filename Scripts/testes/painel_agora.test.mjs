// Testes do painel "Agora": api/recentes.js, api/pontos.js e compararJanela() dos dois app.js.
// Uso: node --test Scripts/testes/painel_agora.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { GET as recentes } from '../../api/recentes.js';
import { GET as pontos } from '../../api/pontos.js';

const ler = (p) => readFileSync(new URL('../../' + p, import.meta.url), 'utf8');
const CAB = 'latitude,longitude,bright_ti4,scan,track,acq_date,acq_time,satellite,confidence,version,bright_ti5,frp,daynight';
const foco = (lat, lon, dia, conf = 'nominal') => `${lat},${lon},300,0.4,0.4,${dia},1600,N20,${conf},2.0NRT,290,1.5,D`;
const DIAS = ['16', '17', '18', '19', '20', '21', '22', '23'].map((d) => '2026-12-' + d);
// focos fora da Bahia em todos os dias, para o arquivo ter tamanho normal
const enchimento = DIAS.flatMap((d) => Array.from({ length: 200 }, () => foco(-30, -60, d)));

async function pedir(funcao, url, corpo, agora = '2026-12-23T14:00:00Z') {
  const RealDate = Date;
  const fetchReal = globalThis.fetch;
  globalThis.fetch = async () => new Response(corpo);
  globalThis.Date = class extends RealDate { constructor(...a) { super(...(a.length ? a : [agora])); } };
  try {
    const r = await funcao(new Request('https://x.test' + url));
    return { status: r.status, json: await r.json() };
  } finally { globalThis.fetch = fetchReal; globalThis.Date = RealDate; }
}
const csv = (...focos) => [CAB, ...enchimento, ...focos, ''].join('\n');

test('dia sem foco na área entra com zero', async () => {
  const { json } = await pedir(recentes, '/api/recentes?celulas=L10C05', csv(foco(-13.5, -43.75, '2026-12-20')));
  assert.deepEqual(json.dias.map((d) => d.focos_noaa20), [0, 0, 0, 0, 1, 0, 0]);
  assert.equal(json.dias[0].data, '2026-12-16');
});

test('área sem nenhum foco devolve 7 dias zerados', async () => {
  const { status, json } = await pedir(recentes, '/api/recentes?celulas=L00C00', csv());
  assert.equal(status, 200);
  assert.equal(json.dias.length, 7);
  assert.equal(json.total_equivalente, 0);
});

test('o dia corrente só entra às 21h UTC e a lista nunca passa de 7', async () => {
  const antes = await pedir(recentes, '/api/recentes', csv(), '2026-12-23T20:59:00Z');
  const depois = await pedir(recentes, '/api/recentes', csv(), '2026-12-23T21:00:00Z');
  assert.equal(antes.json.dias.at(-1).data, '2026-12-22');
  assert.equal(depois.json.dias.at(-1).data, '2026-12-23');
  assert.equal(depois.json.dias.length, 7);
});

test('célula da borda não conta foco fora do retângulo, e a soma das células dá a Bahia', async () => {
  const focos = [];
  for (let lat = -19; lat < -8; lat += 0.13) for (let lon = -47.3; lon < -37; lon += 0.17) focos.push(foco(lat.toFixed(4), lon.toFixed(4), '2026-12-20'));
  const corpo = csv(...focos);
  const todas = [];
  for (let i = 0; i < 21; i++) for (let j = 0; j < 16; j++) todas.push(`L${String(i).padStart(2, '0')}C${String(j).padStart(2, '0')}`);
  const bahia = await pedir(recentes, '/api/recentes', corpo);
  const celulas = await pedir(recentes, '/api/recentes?celulas=' + todas.join(','), corpo);
  assert.ok(bahia.json.total_noaa20 > 1000);
  assert.equal(celulas.json.total_noaa20, bahia.json.total_noaa20);
  const fora = await pedir(recentes, '/api/recentes?celulas=L10C00', csv(foco(-13.5, -46.9, '2026-12-20')));
  assert.equal(fora.json.total_noaa20, 0);
});

test('arquivo vazio, HTML ou sem coluna vira erro, nunca zero focos', async () => {
  const semConfianca = csv().replace('confidence', 'conf');
  for (const corpo of ['', '<html>manutencao</html>', CAB + '\n', semConfianca]) {
    assert.equal((await pedir(recentes, '/api/recentes', corpo)).status, 502);
    assert.equal((await pedir(pontos, '/api/pontos?modo=recentes', corpo)).status, 502);
  }
  assert.equal((await pedir(pontos, '/api/pontos?modo=recentes', csv())).status, 200);
});

test('os fatores da API são os mesmos da série publicada', async () => {
  const { json } = await pedir(recentes, '/api/recentes', csv());
  const f = json.fator_noaa20_para_snpp;
  const tabela = JSON.parse(ler('site/data/calendario_bahia.json')).metodo.razao_snpp_noaa20_por_mes;
  Object.entries(tabela).forEach(([mes, v]) => assert.equal(v, ['09', '10'].includes(mes) ? f.setembro_e_outubro : f.resto_do_ano, mes));
});

test('na virada de outubro para novembro cada dia usa o fator do seu mês', async () => {
  const dias = ['27', '28', '29', '30', '31'].map((d) => '2026-10-' + d).concat('2026-11-01', '2026-11-02');
  const corpo = [CAB, ...dias.flatMap((d) => Array.from({ length: 1000 }, () => foco(-13.5, -43.75, d))), ''].join('\n');
  const { json } = await pedir(recentes, '/api/recentes', corpo, '2026-11-03T14:00:00Z');
  assert.deepEqual(json.dias.map((d) => d.focos_equivalentes), [1079, 1079, 1079, 1079, 1079, 1021, 1021]);
  assert.equal(json.total_equivalente, Math.round(5000 * 1.0791 + 2000 * 1.0205));
});

test('URL fora do padrão do site dá 400', async () => {
  for (const u of ['celulas=lixo', 'celulas=', 'celulas=L01C01,L01C01', 'celulas=L02C01,L01C01', 'celulas=L01C01&celulas=L01C02', 'x=1']) {
    assert.equal((await pedir(recentes, '/api/recentes?' + u, csv())).status, 400, u);
  }
  for (const u of ['modo=recentes&modo=x', 'modo=dia&data=2024-09-26', 'modo=dia&sat=viirs&data=2024-09-26', 'modo=dia&data=2024-09-26&sat=viirs&sat=modis']) {
    assert.equal((await pedir(pontos, '/api/pontos?' + u, csv())).status, 400, u);
  }
});

test('mapa por dia usa o NOAA-20 quando o S-NPP falhou', async () => {
  process.env.FIRMS_MAP_KEY = 'x'.repeat(32);
  const fetchReal = globalThis.fetch;
  globalThis.fetch = async (u) => new Response(u.includes('data_availability')
    ? 'data_id,min_date,max_date\nVIIRS_SNPP_SP,2012-01-20,2026-11-02\nVIIRS_NOAA20_SP,2018-04-01,2026-12-01\n'
    : CAB + '\n' + foco(-12, -42, '2024-09-26'));
  try {
    for (const [data, produto, falha] of [['2024-09-25', 'VIIRS_SNPP_SP', false], ['2024-09-26', 'VIIRS_NOAA20_SP', true],
      ['2026-11-01', 'VIIRS_SNPP_SP', false], ['2026-11-02', 'VIIRS_NOAA20_SP', false]]) {
      const j = await (await pontos(new Request(`https://x.test/api/pontos?modo=dia&data=${data}&sat=viirs`))).json();
      assert.deepEqual([j.produto, j.falha_snpp, j.pontos.length], [produto, falha, 1], data);
    }
  } finally { globalThis.fetch = fetchReal; }
});

for (const arq of ['site/app.js', 'site/pt/app.js']) {
  const fonte = ler(arq);
  const trecho = fonte.slice(fonte.indexOf('const MIN_ESPERADO_JANELA'), fonte.indexOf('let pedidoAgora'));
  const compararJanela = new Function(trecho + 'return compararJanela;')();
  const mensal = (out, nov) => ({ 10: out, 11: nov });
  const nm = { mediana: mensal(3100, 300), p25: mensal(2480, 240), p75: mensal(3720, 360), media: mensal(3100, 300) };

  test(`${arq}: na virada, cada dia usa o normal do próprio mês`, () => {
    const dias = ['2026-10-27', '2026-10-28', '2026-10-29', '2026-10-30', '2026-10-31', '2026-11-01', '2026-11-02'].map((data) => ({ data }));
    const c = compararJanela(dias, 520, nm);
    assert.ok(Math.abs(c.esperado.mediana - 520) < 1e-9);
    assert.deepEqual([c.meses, c.classe, c.anomalia, c.poucos], [[10, 11], 'normal', 0, false]);
  });

  test(`${arq}: esperado pequeno fica sem percentual`, () => {
    const pouco = { mediana: mensal(3, 3), p25: mensal(0, 0), p75: mensal(5, 5), media: mensal(3, 3) };
    assert.equal(compararJanela([{ data: '2026-11-05' }], 40, pouco).poucos, true);
  });
}

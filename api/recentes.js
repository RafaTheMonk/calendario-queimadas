// Focos dos últimos dias na área do site, a partir do arquivo de quase tempo real do NASA FIRMS.
// O navegador não consegue ler o arquivo direto (o servidor da NASA não libera CORS), por isso esta função
// baixa, filtra e devolve só a contagem por dia. Resposta guardada em cache por 1 hora.
//
// Área: sem parâmetros, o retângulo da Bahia. Com ?celulas=L14C05,L14C06,..., só os focos cujo ponto mais
// próximo da grade NASA POWER (0,5 x 0,625 grau) está na lista. O retângulo da Bahia vale nos dois casos, como na
// série histórica por célula (Scripts/estender_2026.py): célula da borda não conta foco de fora.

const URL_FIRMS = 'https://firms.modaps.eosdis.nasa.gov/data/active_fire/noaa-20-viirs-c2/csv/J1_VIIRS_C2_South_America_7d.csv';
const AREA_BAHIA = { lonMin: -46.62, lonMax: -37.34, latMin: -18.35, latMax: -8.53 };
const GRADE = { lon0: -46.875, dlon: 0.625, nlon: 16, lat0: -18.5, dlat: 0.5, nlat: 21 };
// NOAA-20 para a régua do Suomi NPP: iguais a metodo.razao_snpp_noaa20_por_mes de site/data/calendario_bahia.json
const FATOR_SET_OUT = 1.0791;
const FATOR_RESTO = 1.0205;
const fatorDoDia = (data) => (['09', '10'].includes(data.slice(5, 7)) ? FATOR_SET_OUT : FATOR_RESTO);
// a última passagem do NOAA-20 sobre a Bahia vai até 17h43 UTC e o dado leva até 3 horas para chegar:
// antes das 21h UTC, o dia corrente ainda está incompleto e fica fora da média
const HORA_DIA_COMPLETO_UTC = 21;
const MAX_DIAS = 7;
// o arquivo da América do Sul tem dezenas de milhares de linhas: muito menos que isso é arquivo com defeito
const MIN_LINHAS = 1000;
const COLUNAS = ['latitude', 'longitude', 'acq_date', 'confidence'];

function celulasDaUrl(url) {
  const bruto = new URL(url).searchParams.get('celulas');
  if (bruto === null) return null;
  const ids = bruto.split(',');
  // lista válida, em ordem e sem repetição, como o site manda: a mesma área tem sempre a mesma URL no cache
  const valida = ids.length <= GRADE.nlat * GRADE.nlon
    && ids.every((s, i) => /^L\d{2}C\d{2}$/.test(s) && (i === 0 || ids[i - 1] < s));
  return valida ? new Set(ids) : undefined;
}

function celulaDe(lat, lon) {
  const i = Math.min(Math.max(Math.round((lat - GRADE.lat0) / GRADE.dlat), 0), GRADE.nlat - 1);
  const j = Math.min(Math.max(Math.round((lon - GRADE.lon0) / GRADE.dlon), 0), GRADE.nlon - 1);
  return 'L' + String(i).padStart(2, '0') + 'C' + String(j).padStart(2, '0');
}

export async function GET(request) {
  // só o parâmetro que o site usa: qualquer outro mudaria a URL e furaria o cache
  const nomes = request && request.url ? [...new URL(request.url).searchParams.keys()] : [];
  const celulas = nomes.length ? celulasDaUrl(request.url) : null;
  if (nomes.length > 1 || (nomes.length && !celulas)) {
    return new Response(JSON.stringify({ erro: 'parâmetros inválidos' }), {
      status: 400, headers: { 'content-type': 'application/json; charset=utf-8', 'cache-control': 'public, s-maxage=3600' },
    });
  }
  try {
    const resp = await fetch(URL_FIRMS, { headers: { 'User-Agent': 'regua-de-fogo' } });
    if (!resp.ok) throw new Error('FIRMS respondeu ' + resp.status);
    const texto = await resp.text();
    const linhas = texto.split('\n');
    const cab = linhas[0].split(',');
    const ix = Object.fromEntries(cab.map((c, i) => [c.trim(), i]));
    if (COLUNAS.some((c) => ix[c] === undefined)) throw new Error('arquivo do FIRMS com colunas inesperadas');
    const porDia = {};
    let validas = 0;
    let removidosBaixa = 0;
    for (let k = 1; k < linhas.length; k++) {
      const c = linhas[k].split(',');
      if (c.length !== cab.length) continue;
      const dia = c[ix.acq_date].trim();
      if (!/^\d{4}-\d{2}-\d{2}$/.test(dia)) continue;
      validas++;
      // todo dia presente no arquivo entra na lista, mesmo sem foco na área: zero também conta na média
      if (porDia[dia] === undefined) porDia[dia] = 0;
      const lat = parseFloat(c[ix.latitude]);
      const lon = parseFloat(c[ix.longitude]);
      if (!(lon > AREA_BAHIA.lonMin && lon < AREA_BAHIA.lonMax && lat > AREA_BAHIA.latMin && lat < AREA_BAHIA.latMax)) continue;
      if (celulas && !celulas.has(celulaDe(lat, lon))) continue;
      const conf = (c[ix.confidence] || '').trim().toLowerCase();
      if (conf === 'low' || conf === 'l') { removidosBaixa++; continue; }
      porDia[dia]++;
    }
    if (validas < MIN_LINHAS) throw new Error('arquivo do FIRMS vazio ou incompleto');
    const agora = new Date();
    const hoje = agora.toISOString().slice(0, 10);
    const incompleto = agora.getUTCHours() < HORA_DIA_COMPLETO_UTC ? hoje : null;
    const dias = Object.keys(porDia).sort()
      .filter((d) => d !== incompleto)
      .slice(-MAX_DIAS)
      .map((d) => ({ data: d, focos_noaa20: porDia[d], focos_equivalentes: Math.round(porDia[d] * fatorDoDia(d)) }));
    const total = dias.reduce((s, d) => s + d.focos_noaa20, 0);
    const corpo = {
      fonte: 'NASA FIRMS, VIIRS NOAA-20, quase tempo real (últimos 7 dias, América do Sul)',
      atualizado_em: resp.headers.get('last-modified'),
      area: celulas ? { celulas: [...celulas] } : AREA_BAHIA,
      fator_noaa20_para_snpp: { setembro_e_outubro: FATOR_SET_OUT, resto_do_ano: FATOR_RESTO },
      dias,
      dia_incompleto_fora: incompleto,
      total_noaa20: total,
      total_equivalente: Math.round(dias.reduce((s, d) => s + d.focos_noaa20 * fatorDoDia(d.data), 0)),
      removidos_confianca_baixa: removidosBaixa,
      observacao: 'Dado provisório de quase tempo real. Não tem a classificação de tipo de foco, então pode incluir fontes industriais: na Bahia inteira elas são cerca de 1% dos focos no ano e de 2% a 4% de dezembro a junho, mas perto de polos industriais (como Camaçari) chegam a quase 30%.',
    };
    return new Response(JSON.stringify(corpo), {
      headers: {
        'content-type': 'application/json; charset=utf-8',
        'cache-control': 'public, s-maxage=1800, stale-while-revalidate=3600',
      },
    });
  } catch (e) {
    return new Response(JSON.stringify({ erro: String(e && e.message ? e.message : e) }), {
      status: 502,
      headers: { 'content-type': 'application/json; charset=utf-8', 'cache-control': 'public, s-maxage=120' },
    });
  }
}

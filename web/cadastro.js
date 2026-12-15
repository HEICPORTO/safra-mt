// Cadastro de fazendas e talhões (Firestore: usuarios/{uid}/fazendas/{id}/talhoes/{id}) + previsão por talhão
const $ = id => document.getElementById(id);
const PROJ = "safra-mt";
const FS = `https://firestore.googleapis.com/v1/projects/${PROJ}/databases/(default)/documents/`;
const esc = t => String(t ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const nf = (x, d = 1) => x == null || isNaN(x) ? "–" : Number(x).toLocaleString("pt-BR", { minimumFractionDigits: d, maximumFractionDigits: d });
const brl = x => x == null || isNaN(x) ? "–" : Number(x).toLocaleString("pt-BR", { style: "currency", currency: "BRL", maximumFractionDigits: 0 });
const safraTxt = s => `${s - 1}/${String(s).slice(2)}`;

// ---------- Firestore (REST + token do usuário)
function toV(v) {
  if (v === null || v === undefined || v === "") return { nullValue: null };
  if (typeof v === "string") return { stringValue: v };
  if (typeof v === "boolean") return { booleanValue: v };
  if (typeof v === "number") return Number.isInteger(v) ? { integerValue: String(v) } : { doubleValue: v };
  if (Array.isArray(v)) return { arrayValue: { values: v.map(toV) } };
  return { mapValue: { fields: Object.fromEntries(Object.entries(v).map(([k, x]) => [k, toV(x)])) } };
}
function fromV(v) {
  if ("stringValue" in v) return v.stringValue;
  if ("integerValue" in v) return Number(v.integerValue);
  if ("doubleValue" in v) return v.doubleValue;
  if ("booleanValue" in v) return v.booleanValue;
  if ("arrayValue" in v) return (v.arrayValue.values || []).map(fromV);
  if ("mapValue" in v) return Object.fromEntries(Object.entries(v.mapValue.fields || {}).map(([k, x]) => [k, fromV(x)]));
  return null;
}
const docObj = d => ({ id: d.name.split("/").pop(), ...Object.fromEntries(Object.entries(d.fields || {}).map(([k, v]) => [k, fromV(v)])) });
async function fs(metodo, caminho, corpo, extra = "") {
  const t = await window.SBAuth.token();
  if (!t) throw new Error("Sessão expirada. Entre de novo.");
  const r = await fetch(FS + caminho + extra, { method: metodo, headers: { Authorization: "Bearer " + t, "Content-Type": "application/json" }, body: corpo ? JSON.stringify(corpo) : undefined });
  if (!r.ok) throw new Error("Firestore " + r.status);
  return r.status === 204 ? {} : r.json();
}
const base = () => "usuarios/" + window.SBAuth.sess.uid + "/fazendas";
async function listar(caminho) {
  const j = await fs("GET", caminho, null, "?pageSize=300");
  return (j.documents || []).map(docObj);
}
async function salvarDoc(caminho, obj) {
  const campos = Object.keys(obj);
  const mask = campos.map(k => "updateMask.fieldPaths=" + encodeURIComponent(k)).join("&");
  await fs("PATCH", caminho, { fields: Object.fromEntries(campos.map(k => [k, toV(obj[k])])) }, "?" + mask);
}
const novoId = () => (crypto.randomUUID ? crypto.randomUUID().replace(/-/g, "").slice(0, 12) : Date.now().toString(36) + Math.random().toString(36).slice(2, 6));

// ---------- estado
let fazendas = [];            // [{id,..., talhoes:[...]}]
let preco = 0;
const histMun = {};           // cache do histórico dos municípios [[ano, sc/ha], ...]
const SB = () => window.SB;

async function histDoMunicipio(cod) {
  if (!cod) return [];
  if (!histMun[cod]) {
    try { const m = await SB().get("municipios/" + cod); histMun[cod] = SB().lj(m.historico_json); } catch (e) { histMun[cod] = []; }
  }
  return histMun[cod];
}

// ---------- cálculo por talhão
// Referência = previsão do município. Se o talhão tem histórico próprio que coincide com o do município
// em pelo menos 2 safras, a previsão é multiplicada pela razão (média própria / média do município), limitada a 0,7–1,3.
async function calcular(t) {
  const P = SB().prev[t.municipio_cod];
  if (!P) return { sem: true };
  const [prev, inf, sup] = P;
  let k = 1, n = 0;
  const hm = await histDoMunicipio(t.municipio_cod);
  const mapa = Object.fromEntries(hm.map(x => [x[0], x[1]]));
  const par = (t.historico || []).filter(h => h && h.sc_ha > 0 && mapa[h.safra] > 0);
  if (par.length >= 2) {
    const a = par.reduce((s, h) => s + h.sc_ha, 0) / par.length, b = par.reduce((s, h) => s + mapa[h.safra], 0) / par.length;
    k = Math.min(1.3, Math.max(0.7, a / b)); n = par.length;
  }
  const area = Number(t.area_ha) || 0;
  const pr = prev * k;
  return { sem: false, mun: prev, prev: pr, inf: inf * k, sup: sup * k, ajustada: n >= 2, n, k, area, prod: pr * area, prodInf: inf * k * area, prodSup: sup * k * area, receita: preco > 0 ? pr * area * preco : null };
}

// ---------- tela
async function carregar() {
  $("fzlista").innerHTML = '<p class="nota">carregando…</p>';
  try {
    const p = await window.SBAuth.lerPerfil(); preco = p && p.preco_saca ? Number(p.preco_saca) : 0;
    $("preco").value = preco || "";
    const fs_ = await listar(base());
    for (const f of fs_) f.talhoes = await listar(base() + "/" + f.id + "/talhoes");
    fazendas = fs_.sort((a, b) => String(a.criado_em).localeCompare(String(b.criado_em)));
    await desenhar();
  } catch (e) { $("fzlista").innerHTML = `<p class="err">Não consegui carregar: ${esc(e.message)}</p>`; }
}

async function desenhar() {
  const cat = SB().cat, safra = SB().safra;
  let aT = 0, aC = 0, prod = 0, rec = 0, soma = 0, somaMun = 0, areaCalc = 0, semPrev = 0;
  let h = "";
  for (const f of fazendas) {
    const aTal = f.talhoes.reduce((s, t) => s + (Number(t.area_ha) || 0), 0);
    aT += Number(f.area_total_ha) || 0; aC += aTal;
    const pct = f.area_total_ha > 0 ? aTal / f.area_total_ha * 100 : 0;
    const linhas = [];
    for (const t of f.talhoes.sort((a, b) => String(a.nome).localeCompare(String(b.nome), "pt-BR"))) {
      const c = await calcular(t);
      if (c.sem) semPrev++;
      else { prod += c.prod; if (c.receita) rec += c.receita; soma += c.prev * c.area; somaMun += c.mun * c.area; areaCalc += c.area; }
      const nm = cat[t.municipio_cod];
      const dif = c.sem ? null : c.prev - c.mun;
      linhas.push(`<tr>
        <td><b>${esc(t.nome)}</b><small>${nm ? esc(nm[0]) + "/" + nm[1] : "município não encontrado"} · ${esc(t.manejo || "")}${t.solo ? " · solo " + esc(t.solo) : ""}</small></td>
        <td class="n">${nf(t.area_ha, 1)} ha</td>
        <td>${esc(t.cultivar || "–")}<small>${esc(t.ciclo || "")}</small></td>
        <td>${t.data_plantio ? new Date(t.data_plantio + "T12:00").toLocaleDateString("pt-BR") : "–"}</td>
        <td class="n">${c.sem ? '<span class="warn">sem previsão</span>' : `<b>${nf(c.prev)}</b> sc/ha<small>${nf(c.inf)} a ${nf(c.sup)} · ${c.ajustada ? "ajustada pelo seu histórico (" + c.n + " safras)" : "referência do município"}</small>`}</td>
        <td class="n">${c.sem ? "–" : `${nf(c.prod, 0)} sc<small>${nf(c.prod * 60 / 1000, 1)} t</small>`}</td>
        <td class="n">${c.sem ? "–" : brl(c.receita)}</td>
        <td class="n">${c.sem ? "–" : `<span class="${dif >= 0 ? "up" : "dn"}">${dif >= 0 ? "+" : ""}${nf(dif)}</span><small>mun. ${nf(c.mun)}</small>`}</td>
        <td style="white-space:nowrap"><button class="mini" data-a="et" data-f="${f.id}" data-t="${t.id}">Editar</button> <button class="mini" data-a="dt" data-f="${f.id}" data-t="${t.id}">Excluir</button></td></tr>`);
    }
    const nm = cat[f.municipio_cod];
    h += `<section class="card fz"><div class="cab"><div><h2>${esc(f.nome)}</h2><span class="nota">${nm ? esc(nm[0]) + "/" + nm[1] : ""}${f.responsavel ? " · " + esc(f.responsavel) : ""}${f.car ? " · CAR " + esc(f.car) : ""}</span></div>
      <div><button class="btn mini" data-a="nt" data-f="${f.id}">+ Talhão</button> <button class="mini" data-a="ef" data-f="${f.id}">Editar fazenda</button> <button class="mini" data-a="df" data-f="${f.id}">Excluir</button></div></div>
      <div class="bar ${pct > 100.5 ? "x" : ""}"><i style="width:${Math.min(100, pct).toFixed(1)}%"></i></div>
      <div class="nota">${nf(aTal, 1)} ha em talhões de ${nf(f.area_total_ha, 1)} ha da fazenda (${nf(pct, 0)}%)${pct > 100.5 ? ' <span class="dn">— talhões somam mais que a área da fazenda</span>' : ""}</div>
      ${f.observacao ? `<p class="nota">${esc(f.observacao)}</p>` : ""}
      ${linhas.length ? `<div class="tb"><table><thead><tr><th>Talhão</th><th style="text-align:right">Área</th><th>Cultivar</th><th>Plantio</th><th style="text-align:right">Previsão safra ${safraTxt(safra)}</th><th style="text-align:right">Produção</th><th style="text-align:right">Receita</th><th style="text-align:right">vs município</th><th></th></tr></thead><tbody>${linhas.join("")}</tbody></table></div>` : '<p class="nota">Nenhum talhão ainda. Clique em “+ Talhão”.</p>'}
    </section>`;
  }
  $("fzlista").innerHTML = h || '<div class="vz">Você ainda não cadastrou nenhuma fazenda.<br><br><button class="btn" data-a="nf">+ Cadastrar minha primeira fazenda</button></div>';
  const med = areaCalc ? soma / areaCalc : null, medM = areaCalc ? somaMun / areaCalc : null;
  $("res").innerHTML = `
    <div class="card"><small>Área cadastrada</small><b>${nf(aC, 0)} ha</b><small>de ${nf(aT, 0)} ha em ${fazendas.length} fazenda(s)</small></div>
    <div class="card"><small>Produção prevista · safra ${safraTxt(safra)}</small><b>${nf(prod, 0)} sc</b><small>${nf(prod * 60 / 1000, 0)} toneladas</small></div>
    <div class="card"><small>Receita estimada</small><b>${preco > 0 ? brl(rec) : "–"}</b><small>${preco > 0 ? "a " + brl(preco).replace(",00", "") + " por saca" : "informe o preço da saca acima"}</small></div>
    <div class="card"><small>Produtividade média prevista</small><b>${nf(med)} sc/ha</b><small>${medM ? "municípios: " + nf(medM) + " sc/ha" : "sem talhões"}</small></div>`;
  $("fznota").innerHTML = (semPrev ? `<span class="warn">${semPrev} talhão(ões) em município sem previsão.</span> ` : "") +
    "A previsão do talhão parte da previsão do município. Se você informar o histórico de pelo menos 2 safras que o sistema também conhece, ela é ajustada pela razão entre a sua média e a do município (limite de 30% para cima ou para baixo). Esse ajuste é simples e ainda não foi validado em teste como o modelo do município. Alertas de clima e risco serão a próxima etapa.";
}

// ---------- formulários
function opcoesMun() {
  const dl = $("dlMun"); if (dl.childElementCount) return;
  dl.innerHTML = Object.entries(SB().cat).sort((a, b) => a[1][0].localeCompare(b[1][0], "pt-BR")).map(([c, m]) => `<option value="${esc(m[0])} - ${m[1]}">`).join("");
}
function codPorTexto(t) {
  t = (t || "").trim().toLowerCase();
  for (const [c, m] of Object.entries(SB().cat)) if (`${m[0]} - ${m[1]}`.toLowerCase() === t) return c;
  return null;
}
const textoMun = c => { const m = SB().cat[c]; return m ? `${m[0]} - ${m[1]}` : ""; };
const fechar = id => $(id).classList.remove("on");

function formFazenda(f) {
  opcoesMun();
  $("ffaz").innerHTML = `<h2>${f ? "Editar fazenda" : "Nova fazenda"}</h2>
    <label>Nome da fazenda *<input id="fNome" required value="${esc(f && f.nome)}"></label>
    <div class="g2"><label>Município da sede *<input id="fMun" list="dlMun" required placeholder="digite e escolha" value="${esc(f ? textoMun(f.municipio_cod) : "")}"></label>
    <label>Área total (hectares) *<input id="fArea" type="number" min="0.1" step="0.1" required value="${f ? f.area_total_ha : ""}"></label></div>
    <div class="g2"><label>Responsável / contato<input id="fResp" value="${esc(f && f.responsavel)}"></label>
    <label>Número do CAR (opcional)<input id="fCar" value="${esc(f && f.car)}"></label></div>
    <label>Observações<textarea id="fObs" rows="2">${esc(f && f.observacao)}</textarea></label>
    <div class="err" id="fErr"></div>
    <div class="rodape"><button type="button" id="fCan">Cancelar</button><button class="btn" type="submit">Salvar fazenda</button></div>`;
  $("fCan").onclick = () => fechar("mdFaz");
  $("ffaz").onsubmit = async e => {
    e.preventDefault();
    const cod = codPorTexto($("fMun").value);
    if (!cod) return $("fErr").textContent = "Escolha o município na lista que aparece ao digitar.";
    const o = { nome: $("fNome").value.trim(), municipio_cod: cod, uf: SB().cat[cod][1], area_total_ha: Number($("fArea").value), responsavel: $("fResp").value.trim(), car: $("fCar").value.trim(), observacao: $("fObs").value.trim(), atualizado_em: new Date().toISOString() };
    const id = f ? f.id : novoId(); if (!f) o.criado_em = o.atualizado_em;
    try { await salvarDoc(base() + "/" + id, o); fechar("mdFaz"); await carregar(); } catch (er) { $("fErr").textContent = "Erro ao salvar: " + er.message; }
  };
  $("mdFaz").classList.add("on");
}

const CICLOS = ["Precoce", "Médio", "Tardio"], SOLOS = ["Arenoso", "Médio", "Argiloso"], MANEJOS = ["Sequeiro", "Irrigado"];
const sel = (id, ops, v, vazio) => `<select id="${id}">${vazio ? '<option value="">não informado</option>' : ""}${ops.map(o => `<option ${o === v ? "selected" : ""}>${o}</option>`).join("")}</select>`;
function linhaHist(h = {}) {
  const sf = SB().safra, ops = []; for (let s = sf - 1; s >= sf - 12; s--) ops.push(`<option value="${s}" ${s === h.safra ? "selected" : ""}>${safraTxt(s)}</option>`);
  return `<div class="hl"><select class="hS">${ops.join("")}</select><input class="hV" type="number" min="0" step="0.1" placeholder="sc/ha" value="${h.sc_ha ?? ""}"><button type="button" class="mini hX">✕</button></div>`;
}
function formTalhao(f, t) {
  opcoesMun();
  const cod = t ? t.municipio_cod : f.municipio_cod;
  $("ftal").innerHTML = `<h2>${t ? "Editar talhão" : "Novo talhão"} <span class="nota">${esc(f.nome)}</span></h2>
    <div class="g2"><label>Nome do talhão *<input id="tNome" required placeholder="Ex.: Talhão 07 - Sede" value="${esc(t && t.nome)}"></label>
    <label>Área (hectares) *<input id="tArea" type="number" min="0.1" step="0.1" required value="${t ? t.area_ha : ""}"></label></div>
    <h3>Localização</h3>
    <label>Município do talhão *<input id="tMun" list="dlMun" required value="${esc(textoMun(cod))}"></label>
    <div class="g2"><label>Latitude (opcional)<input id="tLat" type="number" step="any" placeholder="-14.5" value="${t && t.lat != null ? t.lat : ""}"></label>
    <label>Longitude (opcional)<input id="tLon" type="number" step="any" placeholder="-56.1" value="${t && t.lon != null ? t.lon : ""}"></label></div>
    <button type="button" class="mini" id="tGps" style="margin-top:6px">Usar a localização deste aparelho</button>
    <h3>Cultura</h3>
    <div class="g2"><label>Cultivar<input id="tCult" placeholder="Ex.: M 8372 IPRO" value="${esc(t && t.cultivar)}"></label>
    <label>Ciclo<select id="tCiclo"><option value="">não informado</option>${CICLOS.map(o => `<option ${t && t.ciclo === o ? "selected" : ""}>${o}</option>`).join("")}</select></label></div>
    <label>Data de plantio<input id="tPlantio" type="date" value="${esc(t && t.data_plantio)}"></label>
    <h3>Solo e manejo</h3>
    <div class="g2"><label>Tipo de solo<select id="tSolo"><option value="">não informado</option>${SOLOS.map(o => `<option ${t && t.solo === o ? "selected" : ""}>${o}</option>`).join("")}</select></label>
    <label>Manejo da água<select id="tManejo">${MANEJOS.map(o => `<option ${(t ? t.manejo : "Sequeiro") === o ? "selected" : ""}>${o}</option>`).join("")}</select></label></div>
    <h3>Histórico de produtividade (últimas safras)</h3>
    <p class="nota" style="margin-top:4px">Informe o que o talhão colheu (sc/ha). Com 2 ou mais safras, a previsão é ajustada para o seu talhão.</p>
    <div id="tHist">${(t && t.historico || []).map(linhaHist).join("")}</div>
    <button type="button" class="mini" id="tHmais" style="margin-top:8px">+ Adicionar safra</button>
    <div class="err" id="tErr"></div>
    <div class="rodape"><button type="button" id="tCan">Cancelar</button><button class="btn" type="submit">Salvar talhão</button></div>`;
  const hist = $("tHist");
  hist.onclick = e => { if (e.target.classList.contains("hX")) e.target.parentElement.remove(); };
  $("tHmais").onclick = () => hist.insertAdjacentHTML("beforeend", linhaHist());
  $("tCan").onclick = () => fechar("mdTal");
  $("tGps").onclick = () => {
    if (!navigator.geolocation) return $("tErr").textContent = "Este aparelho não informa localização.";
    navigator.geolocation.getCurrentPosition(p => { $("tLat").value = p.coords.latitude.toFixed(5); $("tLon").value = p.coords.longitude.toFixed(5); $("tErr").textContent = ""; }, () => $("tErr").textContent = "Não foi possível obter a localização (permissão negada?).");
  };
  $("ftal").onsubmit = async e => {
    e.preventDefault();
    const c = codPorTexto($("tMun").value);
    if (!c) return $("tErr").textContent = "Escolha o município na lista que aparece ao digitar.";
    const hs = [...hist.querySelectorAll(".hl")].map(r => ({ safra: Number(r.querySelector(".hS").value), sc_ha: Number(r.querySelector(".hV").value) })).filter(h => h.sc_ha > 0);
    if (new Set(hs.map(h => h.safra)).size < hs.length) return $("tErr").textContent = "Há safra repetida no histórico.";
    const lat = $("tLat").value, lon = $("tLon").value;
    const o = { nome: $("tNome").value.trim(), area_ha: Number($("tArea").value), municipio_cod: c, uf: SB().cat[c][1], lat: lat === "" ? null : Number(lat), lon: lon === "" ? null : Number(lon),
      cultivar: $("tCult").value.trim(), ciclo: $("tCiclo").value, data_plantio: $("tPlantio").value, solo: $("tSolo").value, manejo: $("tManejo").value, historico: hs, atualizado_em: new Date().toISOString() };
    const id = t ? t.id : novoId(); if (!t) o.criado_em = o.atualizado_em;
    try { await salvarDoc(base() + "/" + f.id + "/talhoes/" + id, o); fechar("mdTal"); await carregar(); } catch (er) { $("tErr").textContent = "Erro ao salvar: " + er.message; }
  };
  $("mdTal").classList.add("on");
}

// ---------- ações
$("fzlista").addEventListener("click", async e => {
  const b = e.target.closest("[data-a]"); if (!b) return;
  const f = fazendas.find(x => x.id === b.dataset.f), t = f && f.talhoes.find(x => x.id === b.dataset.t), a = b.dataset.a;
  try {
    if (a === "nf") formFazenda(null);
    else if (a === "ef") formFazenda(f);
    else if (a === "nt") formTalhao(f, null);
    else if (a === "et") formTalhao(f, t);
    else if (a === "dt" && confirm(`Excluir o talhão "${t.nome}"?`)) { await fs("DELETE", base() + "/" + f.id + "/talhoes/" + t.id); await carregar(); }
    else if (a === "df" && confirm(`Excluir a fazenda "${f.nome}" e seus ${f.talhoes.length} talhão(ões)?`)) {
      for (const x of f.talhoes) await fs("DELETE", base() + "/" + f.id + "/talhoes/" + x.id);
      await fs("DELETE", base() + "/" + f.id); await carregar();
    }
  } catch (er) { alert("Erro: " + er.message); }
});
$("novaFaz").onclick = () => formFazenda(null);
$("preco").onchange = async () => {
  preco = Number($("preco").value) || 0;
  try { await window.SBAuth.gravarPerfil({ preco_saca: String(preco) }); } catch (e) {}
  desenhar();
};
$("bFaz").onclick = () => { $("faz").classList.add("on"); carregar(); };
$("fechaFaz").onclick = () => $("faz").classList.remove("on");
document.addEventListener("safra-mudou", () => { if ($("faz").classList.contains("on") && fazendas) desenhar(); });
document.addEventListener("safra-auth", e => {
  $("bFaz").style.display = e.detail ? "" : "none";
  if (!e.detail) { $("faz").classList.remove("on"); fazendas = []; }
});
if (window.SBAuth && window.SBAuth.sess) $("bFaz").style.display = "";

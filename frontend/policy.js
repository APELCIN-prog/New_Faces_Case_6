// Все результаты привязаны к текущей редакции текста. Вкладки загружаются по запросу.
const reviewButtons = [...document.querySelectorAll('.sections button')];
const renderReview = {score: renderScore, analyze: renderTerms, simulate: renderEvents, audit: renderAudit};
let revision = 0;
let upload = 0;

function clearReview() {
  revision++;
  $('review').hidden = $('report').hidden = true;
  $('question').value = '';
  $('question').placeholder = 'Опишите ситуацию…';
  for (const id of ['analysisResults','scoreResults','simResults','qaResult','auditResults','analyzeStatus']) {
    $(id).replaceChildren();
  }
}

function showSource(visible) {
  $('sourcePanel').hidden = !visible;
  $('editText').hidden = $('review').hidden;
  $('editText').textContent = visible ? 'Скрыть текст' : 'Текст полиса';
  $('editText').setAttribute('aria-expanded', String(visible));
  fitEditors();
}

function focusEditor() {
  $('editor').hidden = false;
  $('editor').scrollIntoView({block:'start'});
}

$('editText').onclick = () => showSource($('sourcePanel').hidden);
$('paste').onclick = () => {
  upload++;
  $('editor').hidden = false;
  if (!$('policyText').value) {
    $('docName').textContent = 'Текст полиса';
    $('analyzeStatus').textContent = '';
  }
  showSource(true);
  $('policyText').focus({preventScroll:true});
  $('policyText').select();
  focusEditor();
};
$('policyText').oninput = () => {
  upload++;
  clearReview();
  $('docName').textContent = 'Текст полиса';
  showSource(true);
};
$('drop').ondragover = () => $('drop').classList.add('drag');
$('drop').ondragleave = $('drop').ondrop = () => $('drop').classList.remove('drag');

async function loadDocument(title, read, sample = false) {
  const ticket = ++upload;
  clearReview();
  $('policyText').value = '';
  $('docName').textContent = title;
  showSource(false);
  $('analyzeStatus').textContent = 'Читаем полис…';
  focusEditor();
  try {
    const text = await read();
    if (ticket !== upload) return;
    $('policyText').value = text;
    $('analyzeStatus').textContent = '';
    if (sample) startReview();
    else showSource(true);
  } catch (error) {
    if (ticket !== upload) return;
    $('analyzeStatus').textContent = error.message;
    showSource(true);
  }
}

$('loadSample').onclick = () => loadDocument('СтрахГарант · КАСКО Стандарт', () => getSample('strakhgarant'), true);
$('loadSampleCheap').onclick = () => loadDocument('Меридиан · КАСКО Эконом', () => getSample('meridian'), true);
$('loadPulse').onclick = () => loadDocument('Пульс · ДМС Расширенный', () => getSample('pulse'), true);
$('loadRitm').onclick = () => loadDocument('Ритм · ДМС Базовый', () => getSample('ritm'), true);
const switches = document.querySelectorAll('.sample-switch button');
for (const button of switches) button.onclick = () => {
  for (const option of switches) {
    option.setAttribute('aria-pressed', String(option === button));
    $(option.getAttribute('aria-controls')).hidden = option !== button;
  }
};
$('file').onchange = () => {
  const file = $('file').files[0];
  if (!file) return;
  $('file').value = '';
  loadDocument(file.name, () => readPolicyFile(file));
};

function startReview() {
  if ($('policyText').value.trim().length < 20) {
    showSource(true);
    $('analyzeStatus').textContent = 'Для разбора нужно хотя бы 20 символов текста полиса.';
    return;
  }
  $('analyzeStatus').textContent = '';
  $('review').hidden = $('report').hidden = false;
  showSource(false);
  selectReview('score');
  focusEditor();
}
$('startReview').onclick = startReview;
for (const button of reviewButtons) button.onclick = () => selectReview(button.id);

async function selectReview(id) {
  const version = revision;
  for (const button of reviewButtons) {
    const selected = button.id === id;
    button.setAttribute('aria-pressed', String(selected));
    $(button.getAttribute('aria-controls')).hidden = !selected;
  }
  const panel = id === 'simulate' ? $('simResults') : $($(id).getAttribute('aria-controls'));
  if (panel.childElementCount) return;
  panel.innerHTML = '<div class="reading" role="status"><span class="spinner"></span>Изучаем условия полиса…</div>';
  try {
    const {ok,data} = await postJSON('/api/v1/policy/' + id, {text:$('policyText').value});
    if (version !== revision) return;
    if (!ok) throw new Error(formatError(data));
    panel.innerHTML = renderReview[id](data);
  } catch (error) {
    if (version !== revision) return;
    panel.innerHTML = '<div class="alert err" role="alert">Не удалось получить результат. <button class="retry">Повторить</button></div>';
    panel.querySelector('button').onclick = () => { panel.replaceChildren(); selectReview(id); };
  }
}

$('report').onclick = async () => {
  const version = revision;
  const button = $('report');
  const initial = button.innerHTML;
  setBusy(button,true,'Готовим PDF…');
  try {
    const r = await fetch('/api/v1/policy/report', {
      method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({text:$('policyText').value})
    });
    if (!r.ok) throw new Error();
    const blob = await r.blob();
    if (version !== revision) return;
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = 'insurance-audit-report.pdf';
    a.click();
    URL.revokeObjectURL(a.href);
    $('analyzeStatus').textContent = '';
  } catch {
    if (version === revision) $('analyzeStatus').textContent = 'Не удалось скачать отчёт. Попробуйте ещё раз.';
  } finally {
    button.innerHTML = initial;
    button.disabled = false;
  }
};

const symbols = {
  medical:'M9 3h6v6h6v6h-6v6H9v-6H3V9h6z',
  unknown:'M5 12h14',
  info:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M12 11v5m0-9v.2',
  coverage:'M12 2 3 6v5q0 7 9 11 9-4 9-11V6z M8 12l3 3 5-6',
  exclusions:'M12 3 2 21h20z M12 9v5m0 3v.1',
  price:'M8 21V4h6a5 5 0 0 1 0 10H5m0 4h10',
  crash_at_fault:'M3 11l3-6h12l3 6v8h-3v-2H6v2H3zM3 11h18M7 14h1m8 0h1',
  theft:'M7 10V8a5 5 0 0 1 10 0M5 10h14v11H5zM12 14v3',
  nature:'M6 14a4 4 0 0 1 0-8 6 6 0 0 1 11 1 4 4 0 0 1 1 8M8 17l-2 4m7-5-2 4m7-2-1 2',
  drunk_crash:'M4 3h16l-8 10zm8 10v8m-5 0h10M8 7h8',
  glass_no_crash:'M2 17 5 6q7-3 14 0l3 11q-10-2-20 0zm12-12-4 6 4-1-3 6',
  paid:'M4 12l5 5L20 6',denied:'M6 6l12 12M18 6 6 18',hole:'M12 6v7m0 4v.1',
  rule:'M4 4h16v16H4zM8 9h8M8 13h6',
};
function icon(name) {
  return `<svg class="symbol" aria-hidden="true" viewBox="0 0 24 24"><path d="${symbols[name] || symbols.rule}"/></svg>`;
}
function outcomeBadge(kind, label) {
  const tone = ['paid','denied'].includes(kind) ? kind : 'hole';
  return `<span class="outcome ${tone}">${icon(tone)}${esc(label)}</span>`;
}

function reasonText(reason) {
  return reason.replace(/^[−-]\d+\s*:\s*/, '')
    .replace(/^нет покрытия «(.+)»$/, '$1')
    .replace('Ассистанс на дороге','Помощь на дороге')
    .replace('прямые отказы сверх типовой нормы', 'Дополнительные основания для отказа')
    .replace('перегруженный раздел исключений', 'Много исключений')
    .replace('переплата ~', 'Цена выше ориентира примерно на ')
    .replace(/\bother\b/g,'прочие ограничения');
}

function renderScore(data) {
  const {score,max_score:max,level,breakdown,deductions,premium_comparison:price} = data;
  const medical = data.product === 'dms';
  if (medical && score == null) return '<h3>Для оценки ДМС нужны условия</h3><p>' + esc(data.note) + '</p>';
  const tone = ['good','warning','bad'].includes(level) ? level : 'warning';
  const titles = {good:'Высокая оценка',warning:'Есть риски',bad:'Низкая оценка'};
  const topics = (medical ? [
    ['coverage','Не подтверждено','В программе не все услуги описаны однозначно. Уточните их у страховщика.'],
    ['exclusions','Исключения','Некоторые услуги исключены из программы. Подробности есть в «Условиях».']
  ] : [
    ['coverage','Покрытие','На оценку больше всего повлияли пробелы в покрытии.'],
    ['exclusions','Исключения','Обратите внимание на условия, при которых могут отказать в выплате.'],
    ['price','Цена полиса','Сравните цену договора с расчётным диапазоном.']
  ]).map(([key,name,tip]) => ({
    key,name,tip,loss:breakdown[key+'_penalty'],items:deductions.filter(d => d.source === key)
  })).sort((a,b) => b.loss - a.loss);
  const tip = topics[0].loss ? topics[0].tip : 'По проверенным условиям баллы не снижены.';
  const groups = topics.map(({key,name,loss,items},i) => {
    const rows = items.map(d => `<li><span>${esc(reasonText(d.reason))}</span><b>−${Math.abs(d.points)}</b></li>`).join('');
    let detail = rows ? `<ul>${rows}</ul>` : '<p>По этому разделу баллы не снижены.</p>';
    let value = loss ? '−' + loss : 'Без вычета';
    if (!medical && key === 'coverage' && rows) detail = '<p>В полисе не нашли покрытие по этим пунктам</p>' + detail;
    if (key === 'price') {
      if (!price?.found) {
        value = 'Нет данных';
        detail = '<p>Не удалось определить цену полиса или страховую сумму. Цена не повлияла на оценку.</p>';
      } else {
        const fair = price.fair_prices;
        const note = price.verdict === 'suspiciously_cheap' ? 'Цена ниже ориентира. Проверьте ограничения.'
          : price.verdict === 'overpaid' ? 'Цена выше ориентира.' : 'Цена в пределах ориентира.';
        detail = `<p>${note} В полисе ${fmt(price.premium)} ₽, расчётный диапазон — ${fmt(fair.min_price)}–${fmt(fair.max_price)} ₽.</p>` + (rows ? detail : '');
      }
    }
    return `<details class="factor" name="factors" ${i === 0 ? 'open' : ''}>
      <summary>${icon(key)}${name}<span class="${loss ? 'loss' : ''}">${value}</span></summary>
      ${detail}</details>`;
  }).join('');
  return `<div class="rating">
    <div class="rating-face ${tone}">
      <div class="meter">
        <svg viewBox="0 0 120 120" aria-hidden="true">
          <circle cx="60" cy="60" r="52"/><circle cx="60" cy="60" r="52" pathLength="100" stroke-dasharray="${score/max*100} 100"/>
        </svg>
        <div><strong>${score}</strong><span>из ${max}</span></div>
      </div>
      <h3>${medical ? 'Полнота ДМС' : titles[tone]}</h3><p>${tip}</p>
      <button class="try-event">Проверить 5 ситуаций <span aria-hidden="true">→</span></button>
    </div>
    <div class="factors"><h3>Из чего сложилась оценка</h3>
      <p>${medical ? 'Проверяем 8 групп услуг. Если покрытие исключено или не подтверждено, вычитаем из 10 баллов 2 за амбулаторную помощь и по 1 за остальные группы. Цены и лимиты не оцениваем.' : 'Начальная оценка — 10 баллов. Минимальная — 1.'}</p>${groups}
    </div>
  </div>`;
}

// Список и пояснение связаны по индексу, длинные тексты показываем по одному.
function reader(title, entries, group) {
  if (!entries.length) return '';
  return `<div class="reader">
    <div><h3>${title}</h3><div class="choices" role="group" aria-label="${title}">
      ${entries.map((row,i) => `<button class="choice" aria-pressed="${i===0}" aria-controls="${group}-${i}">
        ${icon(row.icon)}<span>${esc(row.name)}</span>${row.label || ''}</button>`).join('')}
    </div></div>
    <div class="answers">${entries.map((row,i) => `<article id="${group}-${i}" ${i ? 'hidden' : ''}>
      ${row.label || ''}<h3>${esc(row.name)}</h3>${row.body}
    </article>`).join('')}</div>
  </div>`;
}
$('review').addEventListener('click', event => {
  if (event.target.closest('.try-event')) {
    $('simulate').focus({preventScroll:true});
    selectReview('simulate');
    return;
  }
  const button = event.target.closest('.choice');
  if (!button) return;
  for (const choice of button.parentElement.children) {
    choice.setAttribute('aria-pressed', String(choice === button));
    $(choice.getAttribute('aria-controls')).hidden = choice !== button;
  }
  if (matchMedia('(max-width: 800px)').matches) {
    $(button.getAttribute('aria-controls')).scrollIntoView({block:'nearest'});
  }
});

function exclusionTopic(item) {
  const topics = {
    alcohol:'Вождение в состоянии опьянения',offroad:'Гонки и бездорожье',
    unofficial_repair:'Ремонт без согласования',terror:'Военные действия и теракты',
    tow:'Эвакуация',assistance:'Помощь на дороге',glass:'Стёкла, фары и зеркала',
    damage:'Повреждение автомобиля',theft:'Угон',nature:'Стихийные бедствия и пожар'
  };
  if (Object.hasOwn(topics,item.category)) return topics[item.category];
  const match = item.original.match(/дополнительное оборудование|естественный износ|моральный вред|такси|каршеринг|передач[ае] управления/i);
  if (!match) return 'Ограничение № ' + item.id;
  return match[0].charAt(0).toUpperCase() + match[0].slice(1);
}
function medicalStatus(service) {
  const covered = service.status === 'covered';
  const excluded = service.status === 'excluded';
  const kind = covered ? 'paid' : excluded ? 'denied' : 'unknown';
  const title = covered ? (service.limited ? 'С условиями' : 'Включено') :
    excluded ? 'Исключено' : service.status === 'conditional' ? 'Уточнить' : 'Не указано';
  const summary = covered ? (service.limited ? 'Проверьте ограничения перед записью.' : 'Услуга входит в программу.') :
    excluded ? 'В программе есть исключение для этой услуги.' :
    service.status === 'conditional' ? 'Условия неоднозначны. Уточните у страховщика, входит ли ваша процедура в программу.' :
    'Не нашли однозначного ответа в тексте. Запросите условия у страховщика.';
  const detail = '<p>' + summary + '</p>' + service.quotes.map(q => '<blockquote>' + esc(q) + '</blockquote>').join('');
  return {kind, title, detail};
}

function medicalReader(services, audit = false) {
  const prompts = {
    outpatient:'Какие клиники и специалисты доступны по программе?',
    lab:'Нужно ли направление и где можно сдать анализы?',
    imaging:'Нужно ли отдельно согласовать МРТ или КТ?',
    ambulance:'В каких районах доступна скорая помощь?',
    hospital:'Входит ли плановая госпитализация или только экстренная?',
    home_visit:'По каким адресам можно вызвать врача?',
    dental:'Какие процедуры входят в лимит и сколько осталось до конца года?',
    telemedicine:'Есть ли ограничения на число онлайн-консультаций?'
  };
  const rows = services.filter(s => !audit || s.status !== 'covered' || s.limited);
  if (!rows.length) return '<h3>Все восемь групп услуг указаны в программе</h3><p>Перед записью уточните доступные клиники и лимиты.</p>';
  const entries = rows.map(s => {
    const {kind, title, detail} = medicalStatus(s);
    return {icon:'medical', name:s.title, label:outcomeBadge(kind,title), body:detail +
      (audit ? '<div class="prompt-card"><strong>Что спросить у страховщика</strong>' + prompts[s.category] + '</div>' : '')};
  });
  return reader(audit ? 'Что стоит уточнить' : 'Услуги по ДМС', entries, audit ? 'check' : 'service');
}
function renderTerms(data) {
  if (data.services) return medicalReader(data.services);
  const covered = data.coverage.map(c => `<span>${icon('paid')}${esc(c.title)}</span>`).join('');
  const entries = data.exclusions.map(e => ({
    icon:'exclusions',name:exclusionTopic(e),
    body:`<p>${esc(e.human)}</p><blockquote>${esc(e.original)}</blockquote>`
  }));
  const terms = reader('Исключения · ' + entries.length,entries,'term');
  return `<h3>Что входит в полис</h3>
    <div class="covered-list">${covered || 'Не удалось определить покрытие.'}</div>
    ${terms || '<p>В тексте не удалось найти исключения.</p>'}`;
}

function eventLabel(verdict, medical = false) {
  if (medical) return outcomeBadge(verdict, verdict === 'paid' ? 'Включено' : verdict === 'denied' ? 'Исключено' : 'Уточнить');
  return outcomeBadge(verdict, verdict === 'paid' ? 'Выплата' : verdict === 'denied' ? 'Отказ' : 'Неясно');
}
function eventExplanation(event) {
  const reason = event.reason.includes('«дыра»') ? 'Договор не даёт однозначного ответа. Уточните этот случай у страховщика.' : event.reason;
  return `<p>${esc(reason)}</p>${event.quote ? `<blockquote>${esc(event.quote)}</blockquote>` : ''}`;
}
function renderEvents(events) {
  const medical = events[0]?.product === 'dms';
  $('question').placeholder = medical ? 'Например, входит ли стоматология?' : 'Например, оплатят ли замену стекла?';
  const names = {crash_at_fault:'ДТП по вашей вине',theft:'Угон автомобиля',nature:'Град или наводнение',
    drunk_crash:'ДТП в состоянии опьянения',glass_no_crash:'Стекло или фара без ДТП'};
  const questions = {
    crash_at_fault:'Какой будет франшиза, если я виноват в ДТП?',
    theft:'Какие документы и ключи нужны для обращения при угоне?',
    nature:'Какие природные явления входят в договор и как подтвердить ущерб?',
    drunk_crash:'Какими документами подтверждают состояние водителя?',
    glass_no_crash:'Можно ли заменить стекло без справки о ДТП и сколько раз за год?'
  };
  const entries = events.map(e => ({
    name:names[e.event_key] || e.title,icon:medical ? 'medical' : e.event_key,label:eventLabel(e.verdict, medical),
    body:eventExplanation(e) + (questions[e.event_key] ?
      `<div class="prompt-card"><strong>Что спросить у страховщика</strong>${esc(questions[e.event_key])}</div>` : '')
  }));
  return reader(medical ? 'Обращение за медицинской помощью' : 'Что произойдёт при ДТП и других событиях',entries,'event') || '<p>События не найдены.</p>';
}
$('askForm').onsubmit = async event => {
  event.preventDefault();
  const version = revision;
  const question = $('question').value.trim();
  if (question.length < 3) { $('qaResult').textContent = 'Опишите ситуацию подробнее.'; return; }
  setBusy($('ask'),true,'Ищем…');
  try {
    const {ok,data} = await postJSON('/api/v1/policy/simulate', {text:$('policyText').value,question});
    if (version !== revision) return;
    if (!ok || !data[0]) throw new Error();
    $('qaResult').innerHTML = `<article>${eventLabel(data[0].verdict, data[0].product === 'dms')}<h3>${esc(question)}</h3>${eventExplanation(data[0])}</article>`;
  } catch {
    if (version === revision) $('qaResult').textContent = 'Не удалось получить ответ. Попробуйте ещё раз.';
  } finally {setBusy($('ask'),false,'Спросить');}
};

function renderAudit(data) {
  if (data.services) return medicalReader(data.services, true);
  const missing = data.missing_coverage;
  const entries = [];
  const summary = data.rag_findings.find(f => f.topic === 'Полнота набора рисков' && f.status === 'hole');
  const list = '<ul>' + missing.map(item => '<li>' + esc(item.title) + '</li>').join('') + '</ul>';
  if (missing.length && !summary) {
    entries.push({
      icon:'coverage',name:'Покрытие рисков',label:outcomeBadge('hole','Уточнить'),
      body:`<p>В тексте не нашли следующие пункты. Уточните, входят ли они в полис.</p>
        ${list}`
    });
  }
  for (const finding of data.rag_findings) {
    const explanation = finding === summary && missing.length ? 'Уточните, входят ли эти риски в полис.' : finding.verdict
      .replace(/\s*\(тематический пересказ корпуса:[\s\S]*$/i,'.')
      .replace(' («дыра» покрытия)','').replaceAll('в корпусе','в правилах')
      .replaceAll('ориентир корпуса','ориентир в правилах').replaceAll('по практике корпуса','по этим правилам');
    const source = [finding.source,finding.section].filter(Boolean).join(' · ');
    const label = finding.status === 'aligned' ? outcomeBadge('paid','Совпадает')
      : finding.status === 'conflict' ? outcomeBadge('denied','Строже') : outcomeBadge('hole','Уточнить');
    entries.push({
      name:finding.topic,icon:'rule',label,
      body:`<p>${esc(explanation)}</p>${finding === summary ? list : ''}
        <details class="reference"><summary>На чём основан вывод</summary>
          ${finding.quote ? `<p>Пересказ правила</p><blockquote>${esc(finding.quote)}</blockquote>` : ''}
          <small>${esc(source)}</small>
          ${/^https?:\/\//i.test(finding.url) ? `<a href="${esc(finding.url)}" target="_blank" rel="noopener noreferrer">Открыть источник ↗</a>` : ''}
        </details>`
    });
  }
  const note = data.rag_findings.length ? '' : '<p class="muted">Доступна только проверка базовых рисков. Сверить условия с источниками не удалось.</p>';
  return (reader('Сверка с правилами',entries,'rule') || '<h3>Базовые риски найдены в тексте</h3>') + note;
}

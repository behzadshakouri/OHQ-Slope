'use strict';
const $ = id => document.getElementById(id);
function setHidden(element, hide) {
  // element.hidden=... does not reflect to the attribute on an <svg> element in
  // at least one real engine (verified directly): the CSS [hidden] rule never
  // applies and the element stays visible. Toggling the attribute directly
  // works on both SVG and HTML elements, so #slope is always hidden/shown
  // through this helper instead of the .hidden property.
  if (hide) element.setAttribute('hidden',''); else element.removeAttribute('hidden');
}
const definitions = [
  ['cohesion_kpa', 'Effective cohesion', 'kPa', 5, 3, 7, 0, 1000],
  ['friction_deg', 'Friction angle', 'degrees', 30, 27, 33, .01, 89],
  ['unit_weight_kn_m3', 'Total unit weight', 'kN/m³', 18, 17, 19, 1, 40],
  ['slope_deg', 'Slope angle', 'degrees', 30, 28, 32, .1, 89],
  ['failure_depth_m', 'Vertical failure depth', 'm', 2, 1.8, 2.2, .01, 100],
];
let currentJob = null, timer = null, exported = null, viewVersion = 0, engineAvailable = false, stabilityEngineSelected = false;
const advanced = [
 ['depth_m','Column depth (m)',2,.1,10], ['cells','Soil cells',16,2,32],
 ['alpha_per_m','Retention α (1/m)',1.5,.01,20], ['n','Retention n',1.6,1.05,5],
 ['theta_res','Residual water content',.05,.001,.99], ['theta_sat','Saturated water content',.4,.001,.99],
 ['specific_storage_per_m','Specific storage (1/m)',.01,.0001,.1], ['pore_connectivity','Pore connectivity L',.5,0,1],
 ['output_interval_h','Output spacing (h)',.25,.05,6], ['solver_step_h','Maximum solver step (h)',1/60,1/600,.1],
];
const hydraulicDefinitions=[
 ['ksat_m_day','Ksat (m/day)',.35,.65,'log_uniform'],
 ['alpha_per_m','α (1/m)',1.2,1.8,'uniform'],
 ['n','Retention n',1.4,1.8,'uniform'],
 ['initial_theta','Initial water content',.28,.32,'uniform'],
];
function hydraulicInputs() {
  $('hydraulic-parameters').replaceChildren();
  for(const [key,label,min,max,distribution] of hydraulicDefinitions) {
    const row=document.createElement('tr'),name=document.createElement('td');name.textContent=label;row.append(name);
    for(const [field,value] of [['min',min],['max',max]]) {
      const td=document.createElement('td'),input=document.createElement('input');
      Object.assign(input,{id:`hydraulic-${key}-${field}`,type:'number',step:'any',value});
      input.setAttribute('aria-label',`${label} ${field}`);td.append(input);row.append(td);
    }
    const td=document.createElement('td'),select=document.createElement('select');select.id=`hydraulic-${key}-distribution`;select.setAttribute('aria-label',`${label} distribution`);
    for(const [value,text] of [['uniform','Uniform'],['log_uniform','Log-uniform']]) {const option=document.createElement('option');option.value=value;option.textContent=text;select.append(option);}
    select.value=distribution;td.append(select);row.append(td);$('hydraulic-parameters').append(row);
  }
}
function hydraulicChanged() {
  const eligible=$('pressure-source').value==='ohq_column'&&$('mode').value==='ensemble';
  const active=eligible&&$('sample-hydraulics').checked;
  $('hydraulic-options').hidden=!eligible;$('sample-hydraulics').disabled=!eligible;$('hydraulic-ranges').hidden=!active;
  document.querySelectorAll('#hydraulic-ranges input,#hydraulic-ranges select').forEach(node=>{node.disabled=!active;});
  const limited=active||$('stability-engine').value==='ohq_json';
  $('samples').max=limited?'100':'10000';if(limited&&Number($('samples').value)>100)$('samples').value='10';
  if($('pressure-source').value==='ohq_column') $('driver-note').textContent=active?'Each realization samples hydraulic and mechanical properties and runs OHQ separately. Transient grid sensitivity remains.':'One OHQ run supplies pressure. Hydraulic inputs and failure depth are fixed; transient grid sensitivity remains.';
}
function parseRainfallSchedule(text) {
  if(!text.trim()) return [];
  return text.trim().split('\n').map((line,index)=>{
    const tokens=line.includes(',')?line.split(',').map(token=>token.trim()):line.trim().split(/\s+/);
    const parts=tokens.map(Number);
    if(tokens.some(token=>token==='')||parts.length!==3||!parts.every(Number.isFinite)) throw new Error(`Rain row ${index+1} needs start hour, end hour and intensity.`);
    return {start_h:parts[0],end_h:parts[1],intensity_mm_h:parts[2]};
  });
}
function rainfallChanged() {
  const hydro=$('pressure-source').value==='ohq_column';
  const scheduled=$('rain-mode').value==='schedule';
  $('rain-single').hidden=scheduled;$('rain-scheduled').hidden=!scheduled;
  $('rainfall').disabled=$('rain-duration').disabled=!hydro||scheduled;
  $('rain-schedule').disabled=!hydro||!scheduled;
}
function formulationChanged() {
  const centred=$('column-formulation').value==='cell_centred';
  $('column-cells').max=centred?'64':'32';
  if(!centred&&Number($('column-cells').value)>32)$('column-cells').value='32';
}
function advancedInputs() {
  $('column-advanced').replaceChildren();
  for(const [key,label,value,min,max] of advanced) {
    const wrapper=document.createElement('div'), text=document.createElement('label'), input=document.createElement('input');
    text.htmlFor=`column-${key}`;text.textContent=label;
    Object.assign(input,{id:`column-${key}`,type:'number',value,min,max,step:key==='cells'?'1':'any'});
    wrapper.append(text,input);$('column-advanced').append(wrapper);
  }
}
const sectionAnalyses = {
  seepage_2d:'2D seepage results',
  seepage_2d_uncertainty:'2D uncertainty results',
  seepage_2d_mcmc:'2D MCMC calibration results',
};
const selectedAnalysis = () => $('analysis').value;
const isSection = () => Object.hasOwn(sectionAnalyses,selectedAnalysis());
const isMcmc = () => selectedAnalysis() === 'seepage_2d_mcmc';
const ARCHIVED_ANALYSIS = 'archived_a1_audit';
const ARCHIVED_RESULT_SCHEMA = 'ohq-slope.a1-archived-workflow.v1';
const isArchived = () => selectedAnalysis() === ARCHIVED_ANALYSIS;
const CALIBRATION_TRACE_ANALYSIS = 'archived_calibration_trace';
const CALIBRATION_TRACE_RESULT_SCHEMA = 'ohq-slope.calibration-trace-report.v1';
const isCalibrationTrace = () => selectedAnalysis() === CALIBRATION_TRACE_ANALYSIS;
let mcmcAvailable = false;
let sectionExample = null;
let sectionSeries = null;
let sectionResultAnalysis;
let archiveCatalogConfigured = false;
let archiveCases = [];

function populateArchiveCases() {
  const select = $('archive-case');
  select.replaceChildren();
  const status = $('archive-catalog-status');
  if (!archiveCatalogConfigured) {
    status.textContent = 'No archived-case catalog is configured on this server.';
    select.disabled = true;
    return;
  }
  if (!archiveCases.length) {
    status.textContent = 'The configured catalog has no archived cases.';
    select.disabled = true;
    return;
  }
  const available = archiveCases.filter(entry => entry.available);
  status.textContent = available.length ?
    `${available.length} of ${archiveCases.length} catalog ${archiveCases.length===1?'entry is':'entries are'} available.` :
    'Every catalog entry is currently unavailable; see each option for detail.';
  select.disabled = false;
  for (const entry of archiveCases) {
    const option = document.createElement('option');
    option.value = JSON.stringify({case_id: entry.case_id, run_id: entry.run_id});
    option.textContent = entry.available ? entry.label : `${entry.label} (unavailable)`;
    option.disabled = !entry.available;
    if (entry.detail) option.title = entry.detail;
    select.append(option);
  }
  const first = Array.from(select.options).find(option => !option.disabled);
  if (first) select.value = first.value;
}
function archiveSelectionValid() {
  const option = $('archive-case').selectedOptions[0];
  return Boolean(option) && !option.disabled;
}
let calibrationTraceCatalogConfigured = false;
let calibrationTraces = [];
function populateCalibrationTraces() {
  const select = $('calibration-trace-id');
  select.replaceChildren();
  const status = $('calibration-trace-catalog-status');
  if (!calibrationTraceCatalogConfigured) {
    status.textContent = 'No calibration-trace catalog is configured on this server.';
    select.disabled = true;
    return;
  }
  if (!calibrationTraces.length) {
    status.textContent = 'The configured catalog has no registered calibration-trial packages.';
    select.disabled = true;
    return;
  }
  const available = calibrationTraces.filter(entry => entry.available);
  status.textContent = available.length ?
    `${available.length} of ${calibrationTraces.length} catalog ${calibrationTraces.length===1?'entry is':'entries are'} available.` :
    'Every catalog entry is currently unavailable; see each option for detail.';
  select.disabled = false;
  for (const entry of calibrationTraces) {
    const option = document.createElement('option');
    option.value = entry.trace_id;
    option.textContent = entry.available ? entry.label : `${entry.label} (unavailable)`;
    option.disabled = !entry.available;
    if (entry.detail) option.title = entry.detail;
    select.append(option);
  }
  const first = Array.from(select.options).find(option => !option.disabled);
  if (first) select.value = first.value;
}
function calibrationTraceSelectionValid() {
  const option = $('calibration-trace-id').selectedOptions[0];
  return Boolean(option) && !option.disabled;
}
function driverChanged() {
  const section = isSection();
  const archived = isArchived();
  const trace = isCalibrationTrace();
  $('stability-inputs').hidden = $('stability-inputs').disabled = section || archived || trace;
  $('section-inputs').hidden = !section;
  $('archive-inputs').hidden = !archived;
  $('calibration-trace-inputs').hidden = !trace;
  const uq = selectedAnalysis() === 'seepage_2d_uncertainty';
  $('section-uq-inputs').hidden = $('section-uq-inputs').disabled = !uq;
  $('section-mcmc-inputs').hidden = $('section-mcmc-inputs').disabled = !isMcmc();
  if (!section) for (const [id] of sectionDimensions) $(id).disabled = true;
  if (!currentJob) {
    $('result-heading').textContent = archived ? 'A1 archived-history audit' : trace ? 'Calibration-trial trace' : section ? sectionAnalyses[selectedAnalysis()] : 'Factor of safety';
    $('empty-prompt').textContent = archived ? 'Choose an archived case and run it to see its software audit.' :
      trace ? 'Choose a registered calibration-trial package and run it to see its recorded trials.' :
      section ? 'Run a scenario to see its pressure and water balance.' :
      'Run a scenario to see its stability response.';
    $('empty-help').hidden = section || archived || trace;
  }
  const hydro=$('pressure-source').value==='ohq_column';
  $('column-inputs').hidden=!hydro;$('prescribed-inputs').hidden=hydro;
  document.querySelectorAll('#column-inputs input,#column-inputs select,#column-inputs textarea').forEach(node=>{node.disabled=!hydro;});
  $('pressure').disabled=hydro;
  $('driver-title').textContent=archived?'Archived-history audit':trace?'Calibration-trial trace':isMcmc()?'Native OHQ-MCMC':uq?'Native OHQ uncertainty':section?'Native OHQ 2D seepage':hydro?'OHQ rainfall column':'Reference calculation';
  $('driver-note').textContent=archived?'Re-checks a stored run\'s software stages against its own saved pressure history. Not a new simulation or forward prediction.':
    trace?'Loads one already-recorded archive of calibration trials and reports its rows exactly as recorded. Runs no solver, optimizer, or source script.':
    isMcmc()?'Fit one material’s saturated conductivity to pressure-head observations.':
    uq?'Repeat the section solve with sampled hydraulic parameters.':
    section?'Run a configured soil section and inspect its pressure response and water balance.':hydro?'Prototype column: one OHQ run supplies pressure. Hydraulic inputs and failure depth are fixed; transient grid sensitivity remains.':'Pressure is supplied by you; no hydrologic simulation is used.';
  $('engine-status').textContent=archived?'Archived audits replay stored data; native OHQ is not required or used.':trace?'Calibration-trial traces replay stored data; native OHQ is not required or used.':engineAvailable?'OHQ console built and available.': 'OHQ is not built. Use Python reference with prescribed pressure, or build the console; see the README.';
  if (isMcmc() && !mcmcAvailable) $('engine-status').textContent = 'Native OHQ-MCMC unavailable. Build it and set OHQ_MCMC_BINARY before starting the dashboard.';
  $('submit').disabled = archived ? !archiveSelectionValid() : trace ? !calibrationTraceSelectionValid() :
    (((section||hydro||$('stability-engine').value==='ohq_json')&&!engineAvailable) || (isMcmc()&&!mcmcAvailable));
  rainfallChanged();
  if (archived || trace) {
    setHidden($('slope'), true); $('slope-dimensions').textContent = ''; $('slope-legend').replaceChildren();
    $('slope-note').textContent = archived ? 'Not applicable to an archived audit.' : 'Not applicable to a calibration-trial trace.';
    $('slope-mode').textContent = archived ? 'Archived audit' : 'Calibration-trial trace';
  } else if (!section) modeChanged();
  else updateSlopePreview();
}

function inputs() {
  $('parameters').replaceChildren();
  for (const [key, label, unit, value, min, max, lower, upper] of definitions) {
    const row = document.createElement('tr');
    const name = document.createElement('td');
    name.textContent = label;
    const small = document.createElement('small'); small.textContent = unit; name.append(small); row.append(name);
    for (const [type, initial] of [['value', value], ['min', min], ['max', max]]) {
      const cell = document.createElement('td');
      if (type !== 'value') cell.className = 'range-cell';
      const input = document.createElement('input');
      Object.assign(input, {type: 'number', id: `${key}-${type}`, value: initial, min: lower, max: upper, step: 'any', required: true});
      input.setAttribute('aria-label', `${label}, ${type}, ${unit}`);
      cell.append(input); row.append(cell);
    }
    $('parameters').append(row);
  }
}
function modeChanged() {
  const ensemble = $('mode').value === 'ensemble';
  $('scenario').classList.toggle('deterministic', !ensemble);
  $('ensemble-options').hidden = !ensemble;
  document.querySelectorAll('.range-cell input').forEach(input => {input.disabled = !ensemble;});
  const hydro=$('pressure-source').value==='ohq_column';
  for(const field of ['min','max']) $('failure_depth_m-'+field).disabled=hydro||!ensemble;
  $('range-help').textContent = ensemble ? 'Each mechanical range is sampled independently and uniformly. These example ranges are illustrative.' : 'The deterministic run uses the value column.';
  hydraulicChanged();
  updateSlopePreview();
}
function defaultStabilityEngine() {
  return engineAvailable ? 'ohq_json' : 'python_reference';
}
function reset() {
  if (sectionExample) $('section-json').value = JSON.stringify(sectionExample, null, 2);
  stabilityEngineSelected = false;
  inputs();advancedInputs();hydraulicInputs();$('sample-hydraulics').checked=false; $('mode').value = 'deterministic';$('pressure-source').value='ohq_column';$('stability-engine').value=defaultStabilityEngine();
  for(const field of ['value','min','max']) $('failure_depth_m-'+field).value='1';
  for(const [id,value] of Object.entries({rainfall:'40','rain-duration':'6',duration:'24',ksat:'0.5','initial-theta':'0.3',base:'sealed','column-formulation':'legacy_top'})) $(id).value=value;
  $('rain-mode').value='single';$('rain-schedule').value='0.5, 1, 40\n1.5, 2.5, 20';
  $('pressure').value = '0, 0\n2, 0.15\n4, 0.35\n6, 0.65\n8, 1\n10, 0.75\n12, 0.45';
  $('samples').value = '2000'; $('seed').value = '42';formulationChanged(); driverChanged(); $('form-error').textContent = '';
}
function scenario() {
  if (isArchived()) {
    if (!archiveSelectionValid()) throw new Error('Choose an available archived case and run.');
    return {analysis: ARCHIVED_ANALYSIS, ...JSON.parse($('archive-case').value)};
  }
  if (isCalibrationTrace()) {
    if (!calibrationTraceSelectionValid()) throw new Error('Choose an available calibration-trial package.');
    return {analysis: CALIBRATION_TRACE_ANALYSIS, trace_id: $('calibration-trace-id').value};
  }
  if (isSection()) {
    const analysis = selectedAnalysis();
    const request = {analysis,section:JSON.parse($('section-json').value)};
    if (analysis === 'seepage_2d_uncertainty') Object.assign(request,{
      ranges:JSON.parse($('section-ranges').value),samples:$('section-samples').valueAsNumber,
      seed:$('section-seed').valueAsNumber,
    });
    if (analysis === 'seepage_2d_mcmc') request.calibration = JSON.parse($('section-calibration').value);
    return request;
  }
  const parameters = {};
  for (const [key] of definitions) {
    parameters[key] = Object.fromEntries(['value', 'min', 'max'].map(field => [field, Number($(`${key}-${field}`).value)]));
    if ($('mode').value === 'deterministic') parameters[key].min = parameters[key].max = parameters[key].value;
  }
  const source=$('pressure-source').value;
  if(source==='ohq_column') {
    parameters.failure_depth_m.min=parameters.failure_depth_m.max=parameters.failure_depth_m.value;
    const column=Object.fromEntries(advanced.map(([key])=>[key,Number($('column-'+key).value)]));
    Object.assign(column,{rainfall_mm_h:Number($('rainfall').value),rain_duration_h:Number($('rain-duration').value),duration_h:Number($('duration').value),ksat_m_day:Number($('ksat').value),initial_theta:Number($('initial-theta').value),base:$('base').value,formulation:$('column-formulation').value});
    if($('rain-mode').value==='schedule') {
      column.rainfall_schedule=parseRainfallSchedule($('rain-schedule').value);
      column.rainfall_mm_h=column.rain_duration_h=0;
    }
    const request={mode:$('mode').value,pressure_source:source,stability_engine:$('stability-engine').value,parameters,column,samples:Number($('samples').value),seed:Number($('seed').value)};
    if($('mode').value==='ensemble'&&$('sample-hydraulics').checked) request.hydraulic_uncertainty=Object.fromEntries(hydraulicDefinitions.map(([key])=>[key,{min:Number($(`hydraulic-${key}-min`).value),max:Number($(`hydraulic-${key}-max`).value),distribution:$(`hydraulic-${key}-distribution`).value}]));
    return request;
  }
  const pressure_history = $('pressure').value.trim().split('\n').map((line, index) => {
    const parts = line.trim().split(/[,\s]+/).map(Number);
    if (parts.length !== 2 || !parts.every(Number.isFinite)) throw new Error(`Pressure row ${index+1} needs two numbers: time, head.`);
    return {time_h: parts[0], head_m: parts[1]};
  });
  return {mode: $('mode').value, pressure_source:source, stability_engine:$('stability-engine').value, parameters, pressure_history,
    samples: Number($('samples').value), seed: Number($('seed').value)};
}
async function api(path, options = {}) {
  const response = await fetch(path, options);
  const value = await response.json();
  if (!response.ok) throw new Error(value.error || `Request failed (${response.status}).`);
  return value;
}
function element(tag, attrs, text) {
  const node = document.createElementNS('http://www.w3.org/2000/svg', tag);
  for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
  if (text !== undefined) node.textContent = text;
  return node;
}
const geometryNumber = new Intl.NumberFormat(undefined, {maximumFractionDigits:4});
const sectionDimensions = [['section-width','width_m'], ['section-height','cell_height_m']];
const materialColors = ['#c4ddd3','#e7cbac','#bccfe7','#d5c9e3','#e7dbac','#bbdbdf'];

function geometryFrame(width, height, lowerElevation = 0) {
  const scale = Math.min(548/width, 212/height);
  const left = (640-width*scale)/2;
  const bottom = (280+height*scale)/2;
  return {x:value=>left+scale*value,y:value=>bottom-scale*(value-lowerElevation)};
}

function drawSectionPreview(drawing, draft, stacks) {
  const {width_m:width, cell_height_m:dz, probes} = draft;
  const height = dz*Math.max(...stacks.map(stack=>stack.length));
  const dx = width/stacks.length;
  const names = [...new Set(stacks.flat())];
  const colors = new Map(names.map((name,index)=>[name,materialColors[index%materialColors.length]]));
  const {x,y} = geometryFrame(width,height);
  const surface = [];
  stacks.forEach((stack,i)=>{
    stack.forEach((material,j)=>{
      drawing.append(element('rect',{x:x(i*dx),y:y((stack.length-j)*dz),
        width:x(dx)-x(0),height:y(0)-y(dz),fill:colors.get(material),class:'slope-cell'}));
    });
    surface.push([x(i*dx),y(stack.length*dz)],[x((i+1)*dx),y(stack.length*dz)]);
  });
  drawing.append(element('polyline',{points:surface.join(' '),class:'slope-ground'}));
  let hasProbe = false;
  for (const [name,probe] of Object.entries(probes ?? {})) {
    if (!Number.isFinite(probe?.x_m) || !Number.isFinite(probe?.elevation_m) ||
        probe.x_m < 0 || probe.x_m > width || probe.elevation_m < 0) continue;
    const column = Math.min(stacks.length-1,Math.floor(probe.x_m/dx));
    if (probe.elevation_m > stacks[column].length*dz) continue;
    const marker = element('circle',{cx:x(probe.x_m),cy:y(probe.elevation_m),r:5,
      class:'slope-probe',tabindex:0,'aria-label':name});
    marker.append(element('title',{},name));
    drawing.append(marker);
    hasProbe = true;
  }
  const fmt = n=>geometryNumber.format(n);
  return {dimensions:[fmt(width)+' m wide',fmt(height)+' m high',stacks.length+' columns',fmt(dz)+' m cells'].join(' · '),
    legend:[...colors,...(hasProbe ? [['Pressure probe','#a4482c']] : [])],
    note:'Horizontal and vertical dimensions use the same scale.'};
}

function stabilityGeometryValue(key, sampled) {
  const values = (sampled ? ['min','max'] : ['value']).map(field=>{
    const input = $(key+'-'+field);
    return input.validity.valid ? input.valueAsNumber : NaN;
  });
  return values[0] <= values.at(-1) ? (values[0]+values.at(-1))/2 : NaN;
}

function drawStabilityPreview(drawing, angle, depth, columnDepth) {
  // A fixed five-metre segment of the idealized slope gives the preview a length reference.
  const radians = angle*Math.PI/180;
  const run = 5*Math.cos(radians);
  const rise = 5*Math.sin(radians);
  const lowerElevation = -Math.max(depth,columnDepth);
  const {x,y} = geometryFrame(run,rise-lowerElevation,lowerElevation);
  const a=[x(0),y(rise)], b=[x(run),y(0)], c=[x(0),y(rise-depth)], d=[x(run),y(-depth)];
  drawing.append(
    element('polygon',{points:[a,b,d,c].join(' '),fill:'#c4ddd3'}),
    element('polyline',{points:[a,b].join(' '),class:'slope-ground'}),
    element('polyline',{points:[c,d].join(' '),class:'slope-failure'}),
    element('line',{x1:a[0],y1:a[1],x2:c[0],y2:c[1],class:'slope-depth'})
  );
  const arcRadius = Math.min(46,Math.hypot(b[0]-a[0],b[1]-a[1])/2);
  if (arcRadius >= 14) {
    const start = [a[0]+arcRadius,a[1]];
    const end = [a[0]+arcRadius*Math.cos(radians),a[1]+arcRadius*Math.sin(radians)];
    drawing.append(
      element('line',{x1:a[0],y1:a[1],x2:start[0]+8,y2:a[1],class:'slope-reference'}),
      element('path',{d:'M '+start.join(' ')+' A '+arcRadius+' '+arcRadius+' 0 0 1 '+end.join(' '),
        class:'slope-reference'})
    );
  }
  for (const point of [a,c]) {
    drawing.append(element('line',{x1:point[0]-5,x2:point[0]+5,y1:point[1],y2:point[1],class:'slope-depth'}));
  }
  if (columnDepth > 0) {
    const base = y(-columnDepth);
    drawing.append(
      element('line',{x1:b[0],y1:b[1],x2:b[0],y2:base,class:'slope-column'}),
      element('line',{x1:b[0]-5,x2:b[0]+5,y1:base,y2:base,class:'slope-depth-cap'})
    );
  }
  const fmt = n=>geometryNumber.format(n);
  return {dimensions:[fmt(angle)+'° slope',fmt(depth)+' m vertical failure depth',
    ...(columnDepth ? [fmt(columnDepth)+' m column'] : [])].join(' · '),
    legend:[['Ground surface','#153d39'],['Failure plane','#a4482c'],
      ...(columnDepth ? [['OHQ column depth','#376888']] : [])],
    note:columnDepth > 0 && depth > columnDepth ?
      'Failure depth extends below the OHQ column.' :
      'Illustrative 5 m segment along the slope. Failure depth is measured vertically.'};
}

function updateSlopePreview(activeDimension) {
  const drawing = $('slope-drawing');
  drawing.replaceChildren();
  const section = isSection();
  const sampling = $('mode').value === 'ensemble';
  $('slope-mode').textContent = section ? '2D seepage grid' :
    sampling ? 'Ensemble midpoint' : 'Stability geometry';
  let preview;
  let message;
  if (section) {
    message = 'Enter valid dimensions and material stacks to preview the section.';
    let draft;
    try { draft = JSON.parse($('section-json').value); } catch {}
    for (const [id,key] of sectionDimensions) {
      $(id).disabled = !draft || typeof draft !== 'object' || Array.isArray(draft);
      if (activeDimension !== id) $(id).value = Number.isFinite(draft?.[key]) ? draft[key] : '';
    }
    const width = draft?.width_m, dz = draft?.cell_height_m, materials = draft?.materials;
    const stacks = Array.isArray(draft?.columns) ? draft.columns.map(column=>column?.materials) : [];
    if (Number.isFinite(width) && width >= .01 && width <= 1000 &&
        Number.isFinite(dz) && dz >= .001 && dz <= 100 && materials &&
        typeof materials === 'object' && !Array.isArray(materials) &&
        stacks.length >= 2 && stacks.length <= 32 &&
        stacks.every(stack=>Array.isArray(stack) && stack.length &&
          stack.every(name=>typeof name === 'string' && Object.hasOwn(materials,name))) &&
        stacks.reduce((sum,stack)=>sum+stack.length,0) <= 300) {
      preview = drawSectionPreview(drawing,draft,stacks);
    }
  } else {
    message = 'Enter a valid slope angle and failure depth to preview the section.';
    const hydro = $('pressure-source').value === 'ohq_column';
    const angle = stabilityGeometryValue('slope_deg',sampling);
    const depth = stabilityGeometryValue('failure_depth_m',sampling && !hydro);
    const column = $('column-depth_m');
    const columnDepth = hydro && column.validity.valid ? column.valueAsNumber || 0 : 0;
    if (Number.isFinite(angle) && Number.isFinite(depth)) {
      preview = drawStabilityPreview(drawing,angle,depth,columnDepth);
    }
  }
  setHidden($('slope'), !preview);
  $('slope-description').textContent = preview ? 'Slope section. '+preview.dimensions : 'Slope preview unavailable';
  $('slope-dimensions').textContent = preview?.dimensions ?? '';
  $('slope-note').textContent = preview?.note ?? message;
  $('slope-legend').replaceChildren(...(preview?.legend ?? []).map(([label,color])=>{
    const item = document.createElement('li');
    const swatch = document.createElement('span');
    swatch.style.backgroundColor = color;
    item.append(swatch,label);
    return item;
  }));
}

function chart(rows) {
  const svg = $('chart'); svg.replaceChildren();
  const width=700, height=290, left=55, right=25, top=25, bottom=45;
  const start=rows[0].time_h, end=rows.at(-1).time_h;
  const maximum=Math.max(1.2, ...rows.map(row=>row.p95))*1.12;
  const x=t=>end===start ? (left+width-right)/2 : left+(t-start)/(end-start)*(width-left-right);
  const y=v=>height-bottom-v/maximum*(height-top-bottom);
  for(let i=0;i<=4;i++) {
    const value=maximum*i/4;
    svg.append(element('line',{x1:left,y1:y(value),x2:width-right,y2:y(value),stroke:'#e4eae7'}));
    svg.append(element('text',{x:left-10,y:y(value)+4,'text-anchor':'end'},value.toFixed(2)));
    const time=start+(end-start)*i/4;
    svg.append(element('text',{x:x(time),y:height-bottom+24,'text-anchor':'middle'},Number(time.toFixed(2))));
  }
  const path=(field)=>rows.map((row,i)=>`${i?'L':'M'}${x(row.time_h)},${y(row[field])}`).join(' ');
  const band=path('p95')+' '+[...rows].reverse().map(row=>`L${x(row.time_h)},${y(row.p05)}`).join(' ')+' Z';
  svg.append(element('path',{d:band,fill:'#d6e9e2'}));
  svg.append(element('line',{x1:left,y1:y(1),x2:width-right,y2:y(1),stroke:'#a4482c','stroke-dasharray':'6 5'}));
  svg.append(element('text',{x:width-right,y:y(1)-8,'text-anchor':'end',fill:'#a4482c'},'FS = 1'));
  svg.append(element('path',{d:path('median'),fill:'none',stroke:'#215c52','stroke-width':3}));
  svg.append(element('text',{x:width/2,y:height-5,'text-anchor':'middle'},'Time (hours)'));
  svg.append(element('text',{x:15,y:18},'FS'));
  return chartCursor(svg,x,y,top,height-bottom);
}
function pressureChart(rows, chartId = 'pressure-chart', quantity = 'Pressure head (m)', axis = 'Time (hours)') {
  const svg=$(chartId);svg.replaceChildren();
  svg.setAttribute('aria-label',quantity+' by '+axis.toLowerCase());
  const left=55,right=675,top=20,bottom=185;
  const low=Math.min(0,...rows.map(row=>row.pressure_p05_m??row.pressure_head_m)), high=Math.max(0.1,...rows.map(row=>row.pressure_p95_m??row.pressure_head_m));
  const start=rows[0].time_h, end=rows.at(-1).time_h;
  const x=t=>end===start ? (left+right)/2 : left+(t-start)/(end-start)*(right-left);
  const y=v=>bottom-(v-low)/(high-low)*(bottom-top);
  for(let i=0;i<=4;i++) {const value=low+(high-low)*i/4;
    svg.append(element('line',{x1:left,y1:y(value),x2:right,y2:y(value),stroke:'#e4eae7'}));
    svg.append(element('text',{x:left-8,y:y(value)+4,'text-anchor':'end'},value.toFixed(2)));
    const time=rows[0].time_h+(rows.at(-1).time_h-rows[0].time_h)*i/4;
    svg.append(element('text',{x:x(time),y:bottom+23,'text-anchor':'middle'},Number(time.toFixed(2))));
  }
  if(rows[0].pressure_p05_m!==undefined) {
    const upper=rows.map((row,i)=>`${i?'L':'M'}${x(row.time_h)},${y(row.pressure_p95_m)}`).join(' ');
    const lower=[...rows].reverse().map(row=>`L${x(row.time_h)},${y(row.pressure_p05_m)}`).join(' ');
    svg.append(element('path',{d:upper+' '+lower+' Z',fill:'#dceaf4'}));
  }
  svg.append(element('path',{d:rows.map((row,i)=>`${i?'L':'M'}${x(row.time_h)},${y(row.pressure_head_m)}`).join(' '),fill:'none',stroke:'#376e96','stroke-width':3}));
  svg.append(element('text',{x:left,y:13},quantity));
  svg.append(element('text',{x:350,y:225,'text-anchor':'middle'},axis));
  if (chartId === 'pressure-chart') return chartCursor(svg,x,y,top,bottom);
}

function chartCursor(svg,x,y,top,bottom) {
  const line = element('line',{y1:top,y2:bottom,class:'playback-cursor'});
  const point = element('circle',{r:4,class:'playback-point'});
  svg.append(line,point);
  return (time,value)=>{
    const position = x(time);
    line.setAttribute('x1',position);
    line.setAttribute('x2',position);
    point.setAttribute('cx',position);
    point.setAttribute('cy',y(value));
  };
}
const animationFields = {
  theta:{label:'Water content',unit:'m³/m³'},
  pressure_head_m:{label:'Pressure head',unit:'m'},
};
let animation = null, animationTimer = null;

function pauseAnimation() {
  if (animationTimer !== null) clearInterval(animationTimer);
  animationTimer = null;
  $('animation-play').textContent = $('stability-play').textContent = 'Play';
}

function initializeAnimation(hydro) {
  pauseAnimation();
  const {histories, column_cells:counts, x_edges_m:edges, cell_height_m:dz} = hydro;
  const frames = histories?.[0]?.length ?? 0;
  $('section-animation').hidden = !frames || !counts || !edges || !dz;
  animation = null;
  if ($('section-animation').hidden) return;

  const {x,y} = geometryFrame(edges.at(-1)-edges[0],Math.max(...counts)*dz);
  const grid = $('animation-grid');
  grid.replaceChildren();
  const cells = counts.map((count,i)=>Array.from({length:count},(_,j)=>{
    const left = edges[i]-edges[0], right = edges[i+1]-edges[0];
    const rect = element('rect',{x:x(left),y:y((count-j)*dz),
      width:x(right)-x(left),height:y(0)-y(dz),class:'animation-cell'});
    const title = element('title',{});
    rect.append(title);
    grid.append(rect);
    return {rect,title};
  }));
  const ranges = {};
  for (const key of Object.keys(animationFields)) {
    let low = Infinity, high = -Infinity;
    for (const history of histories) for (const frame of history) {
      low = Math.min(low,...frame[key]);
      high = Math.max(high,...frame[key]);
    }
    ranges[key] = {low,high};
  }
  animation = {histories,cells,ranges};
  $('animation-frame').max = frames-1;
  $('animation-frame').value = 0;
  $('animation-frame').disabled = $('animation-play').disabled = frames < 2;
  drawAnimationFrame();
}

function drawAnimationFrame() {
  if (!animation) return;
  const slider = $('animation-frame');
  const index = Number(slider.value);
  const key = $('animation-field').value;
  const {label,unit} = animationFields[key];
  const {histories,cells,ranges} = animation;
  const {low,high} = ranges[key];
  const fmt = value=>Number(value.toPrecision(4)).toString();
  $('animation-low').textContent = fmt(low)+' '+unit;
  $('animation-high').textContent = fmt(high)+' '+unit;
  const time = fmt(histories[0][index].time_h)+' h';
  $('animation-time').textContent = time;
  slider.setAttribute('aria-valuetext',time);
  $('animation-grid').setAttribute('aria-label',label+' across the section at '+time);
  cells.forEach((column,i)=>column.forEach(({rect,title},j)=>{
    const value = histories[i][index][key][j];
    const fraction = high === low ? .5 : (value-low)/(high-low);
    const pale = [239,246,235], dark = [19,75,124];
    const rgb = pale.map((channel,k)=>Math.round(channel+fraction*(dark[k]-channel)));
    rect.setAttribute('fill','rgb('+rgb.join(',')+')');
    title.textContent = 'Column '+(i+1)+', layer '+(j+1)+': '+fmt(value)+' '+unit;
  }));
}

function togglePlayback(slider, button, draw) {
  if (animationTimer !== null) {
    pauseAnimation();
    return;
  }
  if (slider.disabled) return;
  if (Number(slider.value) === Number(slider.max)) {
    slider.value = 0;
    draw();
  }
  button.textContent = 'Pause';
  animationTimer = setInterval(()=>{
    slider.value = Number(slider.value)+1;
    draw();
    if (Number(slider.value) >= Number(slider.max)) pauseAnimation();
  },180);
}

let stabilityPlayback = null;

function drawStabilityFrame() {
  if (!stabilityPlayback) return;
  const {rows,ensemble,stabilityCursor,pressureCursor} = stabilityPlayback;
  const slider = $('stability-frame');
  const {time_h,median,p05,p95,pressure_head_m} = rows[Number(slider.value)];
  const time = Number(time_h.toPrecision(5))+' h';
  const fs = ensemble ? 'Median FS '+median.toFixed(3)+' (5–95%: '+p05.toFixed(3)+'–'+p95.toFixed(3)+')' :
    'FS '+median.toFixed(3);
  $('stability-time').textContent = time;
  slider.setAttribute('aria-valuetext',time);
  $('stability-frame-values').textContent = fs+' · '+(ensemble ? 'Median pressure head ' : 'Pressure head ')+pressure_head_m.toFixed(3)+' m';
  stabilityCursor(time_h,median);
  if (pressureCursor) pressureCursor(time_h,pressure_head_m);
}

function drawSectionResultChart() {
  const rows = sectionSeries[$('section-probe').value];
  if (sectionResultAnalysis === 'seepage_2d_mcmc') {
    pressureChart(rows,'section-chart','Saturated conductivity (m/day)','Native sample index');
  } else {
    pressureChart(rows,'section-chart');
  }
}

function showSectionResult(data) {
  sectionResultAnalysis = data.analysis;
  const mcmc = data.analysis === 'seepage_2d_mcmc';
  const uq = data.analysis === 'seepage_2d_uncertainty';
  $('section-animation').hidden = mcmc || uq;
  $('section-probe-label').textContent = mcmc ? 'Chain' : 'Pressure probe';
  const note = $('section-result-note');
  if (mcmc) {
    const {p05,median,p95} = data.ksat_m_day;
    $('section-budget').textContent = data.material+' · '+data.samples+' retained samples · Median Ksat '+
      median.toPrecision(4)+' m/day · 5–95% sample range '+p05.toPrecision(4)+'–'+p95.toPrecision(4)+' m/day';
    note.textContent = 'Inspect both traces and assess convergence before interpreting the retained samples.';
    sectionSeries = Object.fromEntries([1,2].map(id=>['Chain '+id,
      data.chain.filter(row=>row.chain===id).map(row=>({time_h:row.sample,pressure_head_m:row.ksat_m_day}))]));
  } else if (uq) {
    $('section-budget').textContent = data.samples+' native OHQ runs · Seed '+data.seed;
    note.textContent = 'Line: median pressure head. Shading: pointwise 5–95% range from the sampled inputs.';
    sectionSeries = Object.fromEntries(Object.entries(data.pressure_head_quantiles_m).map(([name,rows])=>
      [name,rows.map(row=>({time_h:row.time_h,pressure_head_m:row.median,
        pressure_p05_m:row.p05,pressure_p95_m:row.p95}))]));
  } else {
    const hydro = data.hydrology;
    initializeAnimation(hydro);
    const volume = hydro.outlet_history.at(-1);
    $('section-budget').textContent = 'Rainfall: '+data.rainfall_total_m3.toPrecision(4)+' m³. Runoff: '+
      volume.cumulative_runoff_m3.toPrecision(4)+' m³. Reviewed excess: '+volume.cumulative_surface_excess_m3.toPrecision(4)+
      ' m³. Seepage: '+volume.cumulative_discharge_m3.toPrecision(4)+' m³. Maximum balance residual: '+
      hydro.water_balance_max_residual_m3.toExponential(2)+' m³.';
    note.textContent = '';
    sectionSeries = data.probes;
  }
  const choices = $('section-probe');
  choices.replaceChildren();
  for (const name of Object.keys(sectionSeries)) {
    const option = document.createElement('option');
    option.value = option.textContent = name;
    choices.append(option);
  }
  drawSectionResultChart();
}

const ARCHIVE_STAGE_LABELS = {
  calibration_objective_full_26h: 'Calibration objective · full 26 h',
  calibration_objective_split_20h: 'Calibration objective · split 20 h',
  hydrology_protocol: 'Hydrology protocol',
  fs_protocol: 'FS protocol',
};
const ARCHIVE_ARTIFACTS_META = [
  ['summary', 'Summary (Markdown)', false],
  ['report', 'Full report (JSON)', false],
  ['pressure_plot', 'Pressure-period plot (PNG)', true],
  ['fs_plot', 'FS-period plot (PNG)', true],
  ['pressure_csv', 'Pressure-period statistics (CSV)', false],
  ['fs_csv', 'FS-period statistics (CSV)', false],
  // Codex 372: four more hydrology-protocol figures, served the same way.
  // residual_normality_plot is the one entry that can be legitimately absent
  // even on an otherwise-completed job (scipy unavailable on that run's
  // host) -- see archive_artifact_availability below, never a dead link.
  ['residual_normality_plot', 'Pooled residual normality plot (PNG)', true],
  ['sensor_residuals_plot', 'Per-sensor residuals plot (PNG)', true],
  ['metrics_plot', 'NRMSE/NSE-by-sensor plot (PNG)', true],
  ['parity_plot', 'Model-vs-measured parity plot (PNG)', true],
  // The one nine-sheet source-comparison workbook (validation/a1_workbook.py),
  // reproducing validate.py's own native-chart xlsx output. Not an image --
  // a plain download link, like summary/report/the two CSVs above.
  ['workbook', 'Source-comparison workbook (XLSX)', false],
  // The narrative Word report (validation/a1_report_writer.py), same opt-in/
  // plain-download treatment as the workbook above.
  ['docx_report', 'Narrative report (DOCX)', false],
];
// These four IDs did not exist until archive_artifact_availability already
// did (Codex 378) -- a job whose result predates that field entirely (no
// archive_artifact_availability at all) necessarily predates these four
// files too, so -- unlike the original six -- they must never default to
// available without the manifest's explicit say-so; doing so would fetch a
// PNG that run's own export never wrote and silently show a broken image.
const ARCHIVE_ARTIFACTS_NEEDING_AVAILABILITY_DATA = new Set([
  'residual_normality_plot', 'sensor_residuals_plot', 'metrics_plot', 'parity_plot', 'workbook',
  'docx_report',
]);
function showArchiveResult(data) {
  const summary = data.scientific_summary;
  $('archive-execution').textContent = `Case ${data.case_id} · run backend ${data.run_backend} · history ${data.history_sha256.slice(0,12)}\u2026. ` +
    (summary.all_stages_completed ? 'All software stages completed.' : 'One or more software stages did not complete -- see the table below.');
  // Explicitly scoped to the 12-criterion baseline -- paper_analytical_0_26
  // is a separate, always-visible field below, never folded in here (Codex
  // 342/346), so this line must never read as an unqualified blanket claim
  // (Codex 358).
  const passText = summary.all_known_source_criteria_pass === true ? 'All 12 baseline source criteria pass.' :
    summary.all_known_source_criteria_pass === false ? 'One or more of the 12 baseline source criteria FAIL.' :
    'Baseline source-criteria coverage is incomplete; pass/fail is not fully known.';
  $('archive-scientific').textContent = `${passText} ${summary.criteria_evaluated_count} of ${summary.expected_criteria_count} expected criteria evaluated.`;
  // paper_analytical_0_26 is deliberately kept OUT of the 12-criterion
  // summary above (Codex 342/346) -- shown here as its own always-visible
  // line so a configured failure is never hidden behind a global pass.
  // Completed jobs saved before supplemental references were added have no
  // such field. Keep those histories readable without rewriting their data.
  const pa = summary.paper_analytical_0_26 ?? {enabled: false};
  const analyticalEl = $('archive-analytical');
  analyticalEl.textContent = '';
  analyticalEl.style.color = '';
  analyticalEl.hidden = !pa.enabled;
  if (pa.enabled) {
    const formatMetric = (value, digits) =>
      typeof value === 'number' && Number.isFinite(value) ? value.toFixed(digits) : 'undefined';
    const criterion = pa.passed === true ? 'PASSES' : pa.passed === false ? 'FAILS' : 'UNDEFINED for';
    const sourceHash = typeof pa.source_sha256 === 'string' ? `${pa.source_sha256.slice(0,12)}\u2026` : 'unavailable';
    analyticalEl.textContent = `Paper analytical reference (Fig. 15 analytical vs. measured, n=${pa.n}): ` +
      `${criterion} the max-relative-error threshold (max rel ${formatMetric(pa.max_rel_pct,1)}%, ` +
      `RMSE ${formatMetric(pa.rmse,3)}). Source sha256 ${sourceHash} -- see Full report (JSON) ` +
      'and FS-period statistics (CSV) below.';
    analyticalEl.style.color = pa.passed === false ? '#a4482c' : '';
  }
  // Only when a supplement is enabled: the baseline-12 figure above can
  // never by itself answer "overall" once an extra, enabled check exists
  // (Codex 358) -- a separate, explicit bottom-line combining both halves.
  // Mirrors the baseline exactly when nothing is enabled, so this line adds
  // nothing then and is correctly left unshown (no change to that case).
  const overallEl = $('archive-overall');
  const overall = summary.overall_pass_including_enabled_supplement;
  overallEl.hidden = !pa.enabled;
  overallEl.textContent = pa.enabled ?
    `Overall, including the enabled paper-analytical supplement: ${overall === true ? 'PASSES' : overall === false ? 'FAILS' : 'UNDEFINED'}.` : '';
  overallEl.style.color = overall === false ? '#a4482c' : '';
  const gaps = $('archive-gaps');
  gaps.replaceChildren();
  const gapEntries = [
    ...summary.known_failing_source_criteria.map(name => ['Failing: ' + name, '#a4482c']),
    ...summary.undefined_source_criteria.map(name => ['Undefined: ' + name, '#8a8a4a']),
    ...summary.coverage_gaps.map(text => ['Gap: ' + text, '#8a8a4a']),
  ];
  for (const [text, color] of gapEntries) {
    const li = document.createElement('li');
    const swatch = document.createElement('span'); swatch.style.backgroundColor = color;
    li.append(swatch, text); gaps.append(li);
  }
  const stages = $('archive-stages');
  stages.replaceChildren();
  for (const [name, entry] of Object.entries(data.software_stage_status)) {
    const row = document.createElement('tr');
    for (const text of [ARCHIVE_STAGE_LABELS[name] ?? name, entry.status, entry.error ?? '']) {
      const td = document.createElement('td'); td.textContent = text; row.append(td);
    }
    stages.append(row);
  }
  const downloads = $('archive-downloads');
  downloads.replaceChildren();
  // Jobs completed before this field existed have no archive_artifact_
  // availability at all. For the ORIGINAL six artifacts (always exported,
  // long before this field existed) that is treated as "unknown" and renders
  // exactly as it always did -- never newly hidden for a job this field
  // simply predates. The four NEWER artifacts get no such benefit of the
  // doubt: a job this field predates necessarily predates them too, so
  // without the manifest's explicit say-so they are treated as unavailable
  // (Codex 378 -- the server should normally backfill this field even for a
  // legacy job's served result, making this branch defense in depth here,
  // not the primary mechanism).
  const availability = data.archive_artifact_availability ?? {};
  for (const [id, label, isImage] of ARCHIVE_ARTIFACTS_META) {
    const li = document.createElement('li');
    const info = availability[id];
    const unavailable = info ? !info.available : ARCHIVE_ARTIFACTS_NEEDING_AVAILABILITY_DATA.has(id);
    if (unavailable) {
      const span = document.createElement('span');
      const reason = info ? info.reason : null;
      span.textContent = `${label}: not available for this run` + (reason ? ` (${reason})` : '.');
      span.className = 'archive-artifact-unavailable';
      li.append(span);
      downloads.append(li);
      continue;
    }
    const url = `/api/jobs/${currentJob}/archive/${id}`;
    const link = document.createElement('a');
    link.href = url; link.textContent = label; link.target = '_blank'; link.rel = 'noopener';
    li.append(link);
    if (isImage) {
      const img = document.createElement('img');
      img.src = url; img.alt = label; img.className = 'archive-plot';
      li.append(document.createElement('br'), img);
    }
    downloads.append(li);
  }
}
const TRACE_ARTIFACTS_META = [
  ['report', 'Full trace report (JSON)', false],
  ['cal12_log', 'cal12_log.json trials (CSV)', false],
  ['calfs_log', 'calfs_log.json trials (CSV)', false],
  ['calfs2_log', 'calfs2_log.json trials (CSV)', false],
  ['calfs3_log', 'calfs3_log.json trials (CSV)', false],
  ['calfs4_log', 'calfs4_log.json trials (CSV)', false],
  ['overview_plot', 'J/Jfs trajectories overview (PNG)', true],
  // Written only when this job's registered catalog entry requested docx
  // (same opt-in as ARCHIVE_ARTIFACTS' own workbook/docx_report) -- see
  // TRACE_ARTIFACTS_NEEDING_AVAILABILITY_DATA below, never shown as a plain
  // always-available link the way the six entries above are.
  ['trial_tables', 'Recorded-trial tables (DOCX)', false],
  ['score_companion_json', 'Derived score companion (JSON)', false],
  ['score_companion_csv', 'Derived score companion (CSV)', false],
];
// These three IDs did not exist until trace_artifact_availability already
// did -- a job whose result predates that field entirely necessarily
// predates these three files too, same reasoning (and same pattern) as
// ARCHIVE_ARTIFACTS_NEEDING_AVAILABILITY_DATA above.
const TRACE_ARTIFACTS_NEEDING_AVAILABILITY_DATA = new Set([
  'trial_tables', 'score_companion_json', 'score_companion_csv',
]);
let traceCandidateData = null;
function showCalibrationTraceCandidates(name) {
  const body = $('calibration-trace-candidates');
  body.replaceChildren();
  if (!traceCandidateData || !name) return;
  for (const row of traceCandidateData.files[name]) {
    const tr = document.createElement('tr');
    const jfs = row.Jfs === null || row.Jfs === undefined ? '\u2014' : row.Jfs.toFixed(4);
    for (const text of [row.trial_index, row.THS, row.MW, row.KS, row.J.toFixed(4), jfs, row.cpu]) {
      const td = document.createElement('td'); td.textContent = text; tr.append(td);
    }
    body.append(tr);
  }
}
function showCalibrationTraceResult(data) {
  $('calibration-trace-summary').textContent =
    `${data.total_trials} recorded trials across ${data.files_in_order.length} source files ` +
    `(case ${data.case_id}). Max difference between each row's stored J and its own J formula, ` +
    `re-derived independently: ${data.max_J_formula_difference}. Replay of already-recorded trials -- ` +
    `no solver, optimizer, or source script was run.`;
  $('calibration-trace-units').textContent = data.units_note ?? '';
  const rows = $('calibration-trace-files');
  rows.replaceChildren();
  for (const name of data.files_in_order) {
    const tr = document.createElement('tr');
    const lowestJ = data.lowest_recorded_J_by_file[name];
    const lowestJfs = data.lowest_recorded_Jfs_by_file[name];
    // J's and Jfs's lowest-recorded values can come from DIFFERENT trials
    // within the same file (e.g. calfs: J trial 2, Jfs trial 4) -- shown as
    // separate trial columns, never implied to describe one candidate.
    for (const text of [name, lowestJ.trial_index, lowestJ.value.toFixed(4),
                         lowestJfs ? lowestJfs.trial_index : '\u2014',
                         lowestJfs ? lowestJfs.value.toFixed(4) : 'not recorded in this file']) {
      const td = document.createElement('td'); td.textContent = text; tr.append(td);
    }
    rows.append(tr);
  }
  traceCandidateData = data;
  const fileSelect = $('calibration-trace-candidate-file');
  fileSelect.replaceChildren();
  for (const name of data.files_in_order) {
    const option = document.createElement('option');
    option.value = name; option.textContent = `${name} (${data.files[name].length} recorded trials)`;
    fileSelect.append(option);
  }
  showCalibrationTraceCandidates(data.files_in_order[0]);
  const downloads = $('calibration-trace-downloads');
  downloads.replaceChildren();
  // Jobs completed before this field existed have no trace_artifact_
  // availability at all. For the original seven artifacts (always exported,
  // long before this field existed) that is treated as "unknown" and
  // renders exactly as it always did. The three optional entries get no
  // such benefit of the doubt (same reasoning as showArchiveResult's own
  // availability handling above): without the manifest's explicit say-so
  // they are treated as unavailable, never fetched as a guessed link.
  const availability = data.trace_artifact_availability ?? {};
  for (const [id, label, isImage] of TRACE_ARTIFACTS_META) {
    const li = document.createElement('li');
    const info = availability[id];
    const unavailable = info ? !info.available : TRACE_ARTIFACTS_NEEDING_AVAILABILITY_DATA.has(id);
    if (unavailable) {
      const span = document.createElement('span');
      const reason = info ? info.reason : null;
      span.textContent = `${label}: not available for this run` + (reason ? ` (${reason})` : '.');
      span.className = 'archive-artifact-unavailable';
      li.append(span);
      downloads.append(li);
      continue;
    }
    const url = `/api/jobs/${currentJob}/trace/${id}`;
    const link = document.createElement('a');
    link.href = url; link.textContent = label; link.target = '_blank'; link.rel = 'noopener';
    li.append(link);
    if (isImage) {
      const img = document.createElement('img');
      img.src = url; img.alt = label; img.className = 'archive-plot';
      li.append(document.createElement('br'), img);
    }
    downloads.append(li);
  }
}
function showResult(data) {
  pauseAnimation();
  const archived = data.schema === ARCHIVED_RESULT_SCHEMA;
  const trace = data.schema === CALIBRATION_TRACE_RESULT_SCHEMA;
  const section = !archived && !trace && Object.hasOwn(sectionAnalyses,data.analysis);
  $('result-heading').textContent = archived ? 'A1 archived-history audit' : trace ? 'Calibration-trial trace' : section ? sectionAnalyses[data.analysis] : 'Factor of safety';
  $('section-result').hidden = !section;
  $('archive-result').hidden = !archived;
  $('calibration-trace-result').hidden = !trace;
  if (archived) {
    $('empty').hidden = $('result').hidden = true;
    showArchiveResult(data);
    return;
  }
  if (trace) {
    $('empty').hidden = $('result').hidden = true;
    showCalibrationTraceResult(data);
    return;
  }
  if (section) {
    $('empty').hidden = $('result').hidden = true;
    showSectionResult(data);
    return;
  }
  $('empty').hidden = true; $('result').hidden = false;
  $('minimum').textContent = data.minimum_fs.median.toFixed(3);
  const ensemble=data.mode==='ensemble';
  $('probability-label').textContent = ensemble ? 'P(min FS < 1)' : 'Threshold crossed';
  $('probability').textContent = ensemble ? `${(100*data.event_probability).toFixed(1)}%` : data.event_probability ? 'Yes' : 'No';
  $('count').textContent = data.samples.toLocaleString();
  $('chart-note').textContent = data.hydraulic_uncertainty_sampled ? 'Solid lines: pointwise medians; shading: 5–95% ranges. Each realization has its own OHQ pressure history. Hydraulic and mechanical inputs are independent.' : ensemble ? 'Solid line: median FS. Shading: 5–95% range. Independent uniform mechanical uncertainty; pressure history held fixed.' : data.ohq_hydrology_used ? 'Fixed mechanical inputs with OHQ-simulated pressure. FS evaluated at the selected output times.' : 'Fixed mechanical inputs with prescribed pressure. FS evaluated at supplied times.';
  if(data.stability_engine==='ohq_json') $('chart-note').textContent+=' FS calculated by the OHQ JSON component and checked against Python.';
  const stabilityCursor = chart(data.series);
  let pressureCursor;
  $('hydrology-result').hidden=!data.ohq_hydrology_used;
  if(data.ohq_hydrology_used) {
    $('water-balance').textContent=`Rainfall total: ${(data.hydrology.rainfall_total_m*1000).toFixed(1)} mm. Maximum water-balance residual: ${data.hydrology.water_balance_max_residual_m3.toExponential(2)} m³ over 1 m², across ${data.hydrology.realizations??1} OHQ run(s). Base: ${data.hydrology.specification.base==='sealed'?'sealed':'unit-gradient drainage'}. Formulation: ${data.hydrology.formulation==='cell_centred'?'cell-centred':'legacy top-reference'}.`;
    pressureCursor = pressureChart(data.series);
  }
  stabilityPlayback = {rows:data.series,ensemble,stabilityCursor,pressureCursor};
  const slider = $('stability-frame');
  slider.max = data.series.length-1;
  slider.value = 0;
  slider.disabled = $('stability-play').disabled = data.series.length < 2;
  drawStabilityFrame();
  $('series').replaceChildren();
  for (const row of data.series) {
    const tr=document.createElement('tr');
    for(const value of [row.time_h,row.pressure_head_m,row.p05,row.median,row.p95]) {
      const td=document.createElement('td'); td.textContent=value.toFixed(3);tr.append(td);
    }
    $('series').append(tr);
  }
  $('assumptions').replaceChildren();
  for(const text of data.assumptions) {const li=document.createElement('li');li.textContent=text;$('assumptions').append(li);}
}
async function history() {
  const data = await api('/api/jobs'); $('jobs').replaceChildren();
  if(!data.jobs.length) {const li=document.createElement('li');li.textContent='No runs yet.';$('jobs').append(li);}
  for(const job of data.jobs.slice(0,8)) {
    const li=document.createElement('li');const button=document.createElement('button');button.className='text-button';
    button.textContent=`${job.mode===ARCHIVED_ANALYSIS?'Archived audit':job.mode===CALIBRATION_TRACE_ANALYSIS?'Calibration-trial trace':sectionAnalyses[job.mode] ?? (job.mode==='ensemble'?'Ensemble':'Deterministic')} · ${new Date(job.created_utc).toLocaleTimeString()}`;
    button.onclick=()=>openJob(job.id);const state=document.createElement('span');state.textContent=job.state;
    li.append(button,state);$('jobs').append(li);
  }
}
async function openJob(id) {
  pauseAnimation();
  clearTimeout(timer); const version=++viewVersion;currentJob=id;exported=null;$('download').disabled=true;
  $('section-result').hidden=true;$('result').hidden=true;$('archive-result').hidden=true;$('calibration-trace-result').hidden=true;$('empty').hidden=false;
  // A stale archive result (its scientific summary and, crucially, its six
  // artifact links -- built from the PREVIOUS currentJob's id) must never be
  // left visible under a newly opened job, including one that is still
  // queued/running or that fails/is cancelled rather than completing (Codex's
  // 340/A27 review, reproduced directly with a synthetic DOM before this fix).
  $('archive-execution').textContent='';$('archive-scientific').textContent='';
  $('archive-analytical').textContent='';$('archive-analytical').hidden=true;$('archive-analytical').style.color='';
  $('archive-overall').textContent='';$('archive-overall').hidden=true;$('archive-overall').style.color='';
  $('archive-gaps').replaceChildren();$('archive-stages').replaceChildren();$('archive-downloads').replaceChildren();
  // Same staleness guard as the archive fields above, for this job type's own result fields.
  $('calibration-trace-summary').textContent='';$('calibration-trace-units').textContent='';
  $('calibration-trace-files').replaceChildren();$('calibration-trace-candidate-file').replaceChildren();
  $('calibration-trace-candidates').replaceChildren();traceCandidateData=null;
  $('calibration-trace-downloads').replaceChildren();
  $('empty').firstElementChild.textContent='Waiting for results from this run.';
  await poll(id, version);
}
async function poll(id, version) {
  try {
    const job=await api(`/api/jobs/${id}`);
    if(version!==viewVersion)return;
    const archivedJob = job.mode === ARCHIVED_ANALYSIS;
    const traceJob = job.mode === CALIBRATION_TRACE_ANALYSIS;
    $('result-heading').textContent = archivedJob ? 'A1 archived-history audit' : traceJob ? 'Calibration-trial trace' : sectionAnalyses[job.mode] ?? 'Factor of safety';
    $('empty-help').hidden = archivedJob || traceJob || Object.hasOwn(sectionAnalyses,job.mode);
    $('state').textContent=job.state;$('progress').value=job.progress;$('status').textContent=job.message;
    $('cancel').hidden=!['queued','running'].includes(job.state);
    if(job.state==='completed') {
      const [result,request,provenance]=await Promise.all(['result','request','provenance'].map(name=>api(`/api/jobs/${id}/${name}`)));
      if(version!==viewVersion)return;
      exported={job,request,result,provenance};showResult(result);$('download').disabled=false;
    }
    if(!['queued','running','completed'].includes(job.state)) $('empty').firstElementChild.textContent='This run did not produce results. See the run-status message.';
    await history();
    if(version===viewVersion && ['queued','running'].includes(job.state))timer=setTimeout(()=>poll(id,version),500);
  } catch(error) {if(version===viewVersion)$('status').textContent=`Unable to read run: ${error.message}`;}
}
$('scenario').addEventListener('submit',async event=>{
  event.preventDefault();$('form-error').textContent='';$('submit').disabled=true;
  try {const request=scenario();const job=await api('/api/jobs',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(request)});await openJob(job.id);}
  catch(error){$('form-error').textContent=error.message;}
  finally{driverChanged();}
});
$('cancel').onclick=async()=>{try{await api(`/api/jobs/${currentJob}`,{method:'DELETE'});}catch(error){$('status').textContent=error.message;}};
$('sample-hydraulics').onchange=hydraulicChanged;
$('column-formulation').onchange=formulationChanged;
$('rain-mode').onchange=rainfallChanged;
$('stability-engine').onchange=()=>{stabilityEngineSelected=true;driverChanged();};
$('mode').onchange=modeChanged;$('reset').onclick=reset;
$('analysis').onchange=driverChanged;
$('archive-case').onchange=()=>{$('submit').disabled=!archiveSelectionValid();};
$('calibration-trace-id').onchange=()=>{$('submit').disabled=!calibrationTraceSelectionValid();};
$('calibration-trace-candidate-file').onchange=()=>showCalibrationTraceCandidates($('calibration-trace-candidate-file').value);
$('scenario').addEventListener('input', ({target}) => {
  if (/^(slope_deg-|failure_depth_m-|column-depth_m$|section-json$)/.test(target.id)) updateSlopePreview();
});
for (const [id, key] of sectionDimensions) {
  $(id).addEventListener('input', () => {
    const control = $(id);
    if (!control.validity.valid || !Number.isFinite(control.valueAsNumber)) {
      $('slope-note').textContent = 'Enter a valid dimension to update the section.';
      return;
    }
    const draft = JSON.parse($('section-json').value);
    draft[key] = control.valueAsNumber;
    $('section-json').value = JSON.stringify(draft, null, 2);
    updateSlopePreview(id);
  });
}
$('animation-play').onclick=()=>togglePlayback($('animation-frame'),$('animation-play'),drawAnimationFrame);
$('stability-play').onclick=()=>togglePlayback($('stability-frame'),$('stability-play'),drawStabilityFrame);
$('stability-frame').oninput=()=>{pauseAnimation();drawStabilityFrame();};
$('animation-field').onchange=drawAnimationFrame;
$('animation-frame').oninput=()=>{pauseAnimation();drawAnimationFrame();};
$('section-probe').onchange=drawSectionResultChart;
$('pressure-source').onchange=()=>{if($('pressure-source').value==='ohq_column') {for(const field of ['value','min','max']) $('failure_depth_m-'+field).value=$('failure_depth_m-value').value;}driverChanged();};
$('download').onclick=()=>{if(!exported)return;const url=URL.createObjectURL(new Blob([JSON.stringify(exported,null,2)],{type:'application/json'}));const link=document.createElement('a');link.href=url;link.download=`slope-${exported.job.id}.json`;link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);};
reset();
api('/examples/seepage-2d.json').then(example=>{
  sectionExample = example;
  if (!$('section-json').value) $('section-json').value = JSON.stringify(example, null, 2);
  if (isSection()) updateSlopePreview();
}).catch(error=>{$('form-error').textContent=error.message;});
api('/api/health').then(health=>{
  engineAvailable=health.ohq_hydrology_available;
  mcmcAvailable=health.ohq_mcmc_available;
  if(!stabilityEngineSelected) $('stability-engine').value=defaultStabilityEngine();
  driverChanged();
}).catch(error=>{$('engine-status').textContent=error.message;});
api('/api/archived-cases').then(data=>{
  archiveCatalogConfigured = data.configured;
  archiveCases = data.cases;
  populateArchiveCases();
  if (isArchived()) driverChanged();
}).catch(error=>{$('archive-catalog-status').textContent=error.message;});
api('/api/calibration-traces').then(data=>{
  calibrationTraceCatalogConfigured = data.configured;
  calibrationTraces = data.traces;
  populateCalibrationTraces();
  if (isCalibrationTrace()) driverChanged();
}).catch(error=>{$('calibration-trace-catalog-status').textContent=error.message;});
history().catch(error=>{$('status').textContent=`Server unavailable: ${error.message}`;});

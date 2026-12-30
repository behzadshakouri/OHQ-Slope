"""Compose a verified column adapter with the shared mechanical calculation."""
from hydrology.column import simulate, validate_column
from hydrology.section import prepare, simulate_section
from uncertainty.section import run_ensemble, validate_ensemble
from uncertainty.section_mcmc import mcmc_binary, prepare_calibration, run_mcmc
from uncertainty.ensemble import run, validate
from uncertainty.coupled import validate_ranges, run_coupled
from stability.ohq_diagnostic import evaluate


def with_stability_engine(request,rows):
    engine=request.get('stability_engine','python_reference')
    if engine not in ('python_reference','ohq_json'):
        raise ValueError('Choose python_reference or ohq_json stability engine.')
    if engine=='ohq_json' and (request['samples']>100 or request['samples']*rows>10000):
        raise ValueError('OHQ JSON stability is limited to 100 realizations and 10000 sample-time evaluations.')
    return {**request,'stability_engine':engine}


def validate_request(request):
    if not isinstance(request,dict):raise ValueError('Scenario must be an object.')
    if 'seismic_load' in request:
        raise ValueError('seismic_load is reserved for a future extension and is not implemented; remove it from the request.')
    if request.get('analysis') == 'archived_a1_audit':
        # Shape only -- this module holds no catalog/state, so it cannot resolve
        # case_id/run_id against anything. backend.server.Jobs (which owns the
        # operator catalog) does the real resolution and dispatch, never this
        # module's own execute(): an archived-audit request never reaches a
        # native/live branch here or anywhere else in this file.
        if set(request) != {'analysis', 'case_id', 'run_id'}:
            raise ValueError('An archived-audit request must contain exactly analysis, case_id, and run_id.')
        if not isinstance(request['case_id'], str) or not isinstance(request['run_id'], str):
            raise ValueError('case_id and run_id must be strings.')
        return dict(request)
    if request.get('analysis') == 'archived_calibration_trace':
        # Shape only, mirroring archived_a1_audit exactly: this module holds no
        # catalog/state, so backend.server.Jobs (which owns the operator's
        # calibration-trace catalog) does the real resolution and dispatch.
        # Never reaches a native/live branch here or anywhere else in this file.
        if set(request) != {'analysis', 'trace_id'}:
            raise ValueError('An archived calibration-trace request must contain exactly analysis and trace_id.')
        if not isinstance(request['trace_id'], str):
            raise ValueError('trace_id must be a string.')
        return dict(request)
    if request.get('analysis') == 'seepage_2d':
        if set(request) != {'analysis', 'section'}:
            raise ValueError('A 2D seepage request must contain analysis and section.')
        prepare(request['section'])
        return dict(request)
    if request.get('analysis') == 'seepage_2d_uncertainty':
        if set(request) != {'analysis','section','ranges','samples','seed'}:
            raise ValueError('Provide a section, hydraulic ranges, sample count, and seed.')
        validate_ensemble(request['section'],request['ranges'],request['samples'],request['seed'])
        return dict(request)
    if request.get('analysis') == 'seepage_2d_mcmc':
        if set(request) != {'analysis','section','calibration'}:
            raise ValueError('Provide a section and calibration settings.')
        prepare_calibration(request['section'], request['calibration'])
        if request['calibration']['samples'] > 2000 or request['calibration']['burn_in'] < 2:
            raise ValueError('Dashboard MCMC supports up to 2000 samples and at least 2 burn-in samples.')
        if mcmc_binary() is None:
            raise ValueError('OHQ-MCMC is unavailable. Configure OHQ_MCMC_BINARY before starting the dashboard.')
        return dict(request)
    source=request.get('pressure_source','prescribed_history')
    if source not in ('prescribed_history','ohq_column'):
        raise ValueError('Choose prescribed_history or ohq_column pressure source.')
    ranges=request.get('hydraulic_uncertainty')
    if ranges is not None and not isinstance(ranges,dict):raise ValueError('hydraulic_uncertainty must be an object.')
    if source=='prescribed_history':
        if ranges:raise ValueError('Hydraulic uncertainty requires OHQ column mode.')
        return with_stability_engine({**validate(request),'pressure_source':source},len(request['pressure_history']))
    # Reuse mechanical validation without pretending these placeholders are
    # hydrologic outputs. They are removed from the normalized stored request.
    mechanical=validate({**request,'pressure_history':[{'time_h':0,'head_m':0},{'time_h':1,'head_m':0}]})
    depth=mechanical['parameters']['failure_depth_m']
    if mechanical['mode']=='ensemble' and not depth['min']==depth['value']==depth['max']:
        raise ValueError('Column mode holds failure depth fixed. Set its min and max equal to its value.')
    column=validate_column(request.get('column'),depth['value'])
    if column.get('surface_boundary')=='reviewed_infiltration':
        raise ValueError('Reviewed infiltration is currently available only in offline hydrology diagnostics; assess it before FS coupling.')
    rows=int(column['duration_h']/column['output_interval_h'])+2
    if rows*mechanical['samples']>1000000:
        raise ValueError('Reduce samples or output times to one million mechanical evaluations.')
    if ranges:
        if mechanical['mode']!='ensemble':raise ValueError('Hydraulic uncertainty requires ensemble mode.')
        if mechanical['samples']>100:raise ValueError('Hydraulic ensembles are limited to 100 OHQ runs per job.')
        mechanical['hydraulic_uncertainty']=validate_ranges(ranges,column,depth['value'])
    else:
        mechanical.pop('hydraulic_uncertainty',None)
    mechanical.pop('pressure_history')
    return with_stability_engine({**mechanical,'pressure_source':source,'column':column},rows)


def execute(request,folder,progress=lambda value:None,message=lambda text:None,cancelled=lambda:False):
    request=validate_request(request)
    if request.get('analysis') == 'seepage_2d':
        message('Running the native OHQ soil grid and checking water balance.')
        progress(.05)
        result = simulate_section(folder/'hydrology', request['section'], cancelled)
        progress(1.)
        return result
    if request.get('analysis') == 'seepage_2d_uncertainty':
        message('Propagating hydraulic parameter uncertainty through OHQ.')
        return run_ensemble(folder/'ensemble',request['section'],request['ranges'],
                            request['samples'],request['seed'],cancelled=cancelled,progress=progress)
    if request.get('analysis') == 'seepage_2d_mcmc':
        message('Preparing the native OHQ-MCMC model.')
        return run_mcmc(folder/'mcmc',request['section'],request['calibration'],cancelled,message)
    evaluator=None;diagnostics=[]
    if request['stability_engine']=='ohq_json':
        def evaluator(mechanical,history,index):
            message(f'Evaluating OHQ JSON stability realization {index+1}.')
            check=evaluate(folder/'stability'/f'{index:04d}',
                           [{**mechanical,'pressure_head_m':row['head_m']} for row in history],cancelled)
            diagnostics.append({key:value for key,value in check.items() if key!='factor_of_safety'})
            return check['factor_of_safety']
    def finish(result):
        result['stability_engine']=request['stability_engine']
        if diagnostics:
            result['stability_diagnostic']={**diagnostics[0],
                'realizations_checked':len(diagnostics),
                'maximum_absolute_difference':max(row['maximum_absolute_difference'] for row in diagnostics)}
        return result
    if request['pressure_source']=='prescribed_history':
        return finish(run(request,progress,cancelled,evaluator))
    if request.get('hydraulic_uncertainty'):
        return finish(run_coupled(request,folder,progress,message,cancelled,evaluator))
    message('Running OHQ rainfall column and checking water balance.')
    progress(.05)
    hydro=simulate(folder/'hydrology',request['column'],request['parameters']['failure_depth_m']['value'],cancelled)
    if cancelled():raise InterruptedError('Run cancelled.')
    progress(.6)
    message('OHQ finished; calculating factor of safety.')
    result=run({**request,'pressure_history':hydro['pressure_history']},lambda value:progress(.6+.4*value),cancelled,evaluator)
    result['hydraulic_uncertainty_sampled']=False
    result['pressure_source']='ohq_column'
    result['ohq_hydrology_used']=True
    result['hydrology']={key:value for key,value in hydro.items() if key!='pressure_history'}
    result['assumptions'][1]='Pressures come from one OHQ vertical-column run; hydraulic inputs and failure depth are fixed across mechanical realizations.'
    result['assumptions'] += ['Column has 1 m² horizontal area, ponding, and a sealed or unit-gradient base; no runoff, evaporation, or lateral flow. Ponded-water surcharge is omitted from mechanical stresses.',
                              hydro['pressure_mapping']+' Spatial convergence must be checked for each new case.',
                              'Initial observation values are reconstructed from known model inputs because the pinned engine exports zero placeholders at time zero.']
    return finish(result)

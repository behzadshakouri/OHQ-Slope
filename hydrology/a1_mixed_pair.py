"""Closed two-cell mixed JSON verification model; independent Decimal BE root."""
from decimal import Decimal, localcontext
import json
from pathlib import Path

from hydrology.a1_material import reference
from hydrology.a1_mixed_pressure_water import TEMPLATE, MU, HEAD_ORIGIN, HEAD_SCALE, RETENTION_TIME, reuse_proof
from validation.reference_history import write_json


def render(folder,source,p,heads,volumes,dt,conductance):
    folder=Path(folder).resolve();folder.mkdir(exist_ok=False);reuse_proof()
    components=json.loads(TEMPLATE.read_text())
    components['A1 Mixed Constant Exchange']={
        'type':'link','typecategory':'Connectors','conductance':{'type':'value','default':'1','unit':'m^2/day'},
        'flow':{'type':'expression','expression':'conductance*(head.s-head.e)/water_scale.s','unit':'1/day','applylimit':'true'},
        'physical_flow':{'type':'expression','expression':'flow*water_scale.s','unit':'m^3/day'}}
    template=folder/'mixed_pair.json';write_json(template,components)
    lines=[f'loadtemplate;filename={source}/resources/main_components.json',f'addtemplate;filename={template}']
    for i,(h,v) in enumerate(zip(heads,volumes)):
        values=dict(p,area=v,depth=1,centroid_elevation=0,initial_water_content=reference(h,p)['water_content'],water_scale=MU)
        lines.append(f'create block;type=A1 Mixed Water,name=Water{i},'+','.join(f'{k}={x:.17g}' for k,x in values.items()))
    for i,(h,v) in enumerate(zip(heads,volumes)):
        values=dict(p,area=v,depth=1,initial_coordinate=HEAD_ORIGIN+h/HEAD_SCALE,head_origin=HEAD_ORIGIN,head_scale=HEAD_SCALE,water_scale=MU,retention_time=RETENTION_TIME)
        lines.append(f'create block;type=A1 Mixed Head,name=Head{i},'+','.join(f'{k}={x:.17g}' for k,x in values.items()))
    for i in range(2):lines.append(f'create link;type=A1 Mixed Probe,name=Probe{i},from=Water{i},to=Head{i}')
    lines.append(f'create link;type=A1 Mixed Constant Exchange,name=Exchange,from=Water0,to=Water1,conductance={conductance:.17g}')
    def obs(name,obj,q):lines.append(f'create observation;type=Observation,name={name},object={obj},expression={q},observed_data=,error_structure=normal,error_standard_deviation=1')
    for i in range(2):
        for label,q in [('water','physical_water'),('pressure','pressure_head'),('constitutive','constitutive_water'),('theta','theta'),('wc','water_content'),('Ky','conductivity_y'),('seed_wc','initial_water_content'),('seed_volume','bulk_volume'),('seed_scale','water_scale')]:obs(f'{label}_{i}',f'Water{i}',q)
        for label,q in [('coordinate','Storage'),('seed_u','initial_coordinate'),('retention','retention_inflow'),('head_constitutive','constitutive_water')]:obs(f'{label}_{i}',f'Head{i}',q)
        obs(f'zero_flow_{i}',f'Probe{i}','flow')
    obs('physical_flow','Exchange','physical_flow')
    settings=dict(simulation_start_time=0,simulation_end_time=dt,initial_time_step=dt,max_timestep_increase_factor=1,minimum_timestep=1e-12,nr_tolerance=1e-12,nr_block_tolerance=1e-12,n_threads=1,make_timeseries_uniform='No',record_results='No',alloutputfile='',observed_outputfile='observations.csv',write_solution_details='Yes',water_jacobian_assembly='Full',update_jacobian_every_iteration='Yes',water_jacobian_relative_step=1e-8,water_nr_state_tolerance=1e-15,nr_niteration_upper=100,maximum_time_allowed=120)
    lines.extend(f'setvalue;object=system,quantity={k},value={x}' for k,x in settings.items());file=folder/'pair.ohq';file.write_text('\n'.join(lines)+'\n');return file


def decimal_root(p,volumes,old_eta,dt,conductance):
    """Monotone scalar root: exact water conservation and positive donor storage."""
    with localcontext() as context:
        context.prec=80
        D=lambda x:Decimal.from_float(float(x))
        v=[D(x) for x in volumes];initial=[D(MU)*D(x) for x in old_eta];duration=D(dt);g=D(conductance)
        por,res,sat,ss,alpha,n,m=[D(p[k]) for k in ('porosity','residual_saturation','maximum_saturation','specific_storage','alpha','n','m')]
        def water(h,volume):
            se=(1+(alpha*max(-h,Decimal(0)))**n)**(-m)
            if se<Decimal('1e-12'):raise ValueError('Reference material floor would be active.')
            return volume*(por*(res+(sat-res)*se)+ss*max(h,Decimal(0)))
        def values(h):
            a=water(h,v[0]);b=(sum(initial)-a-v[1]*por*sat)/(v[1]*ss)
            if b<=0:raise ValueError('Analytical donor branch must stay positive.')
            return a-initial[0]-duration*g*(b-h),a,b
        lo,hi=Decimal('-.001'),Decimal('.0001');flo=values(lo)[0];fhi=values(hi)[0]
        if not flo<0<fhi:raise ValueError('Predeclared monotone BE bracket failed.')
        for count in range(160):
            mid=(lo+hi)/2;fm=values(mid)[0]
            if fm<=0:lo=mid
            else:hi=mid
            if hi-lo<=Decimal('2e-15'):break
        else:raise ValueError('Independent reference bisection budget exceeded.')
        h=(lo+hi)/2;f,a,b=values(h);water_b=water(b,v[1]);balance=float(abs(f/duration))
        result=dict(pressure_m=[float(h),float(b)],water_m3=[float(a),float(water_b)],
                    pressure_decimal=[str(h),str(b)],water_decimal=[str(a),str(water_b)],
                    initial_water_decimal=[str(x) for x in initial],bracket_m=[float(lo),float(hi)],
                    bracket_width_m=float(hi-lo),iterations=count+1,precision_digits=80,
                    max_BE_residual_m3_day=balance,global_mass_m3=float(abs(a+water_b-sum(initial))),
                    monotonicity='C_A + dt*G*(1+C_A/C_B)>0 on declared positive-donor branch')
        if result['bracket_width_m']>2e-15 or balance>1e-8:raise ValueError('Independent root accuracy gate failed.')
        return result

import copy
import unittest

from validation.probe_diagnosis import (
    first_upward_bracket, mapped_history, probe_stencil, vertical_projection,
)


def grid(factor=1):
    dz=.25/factor;counts=[4*factor,2*factor];heights=[1.,.5]
    histories=[]
    for i,n in enumerate(counts):
        rows=[]
        for t in (0.,1.):
            z=[heights[i]-(j+.5)*dz for j in range(n)]
            rows.append({'time_h':t,'pressure_head_m':[2*(i+.5)+3*v+4+t for v in z],
                         'theta':[.1+.02*v+.01*t for v in z]})
        histories.append(rows)
    return {'column_cells':counts,'x_edges_m':[0.,1.,2.],'cell_height_m':dz,
            'surface_elevation_m':heights,'histories':histories}


class ProbeDiagnosisTests(unittest.TestCase):
    def test_actual_mapper_weights_reproduce_affine_field_without_mutation(self):
        run=grid();before=copy.deepcopy(run)
        stencil=probe_stencil(run,1.,.25)
        self.assertEqual(len(stencil['entries']),4)
        for entry in stencil['entries']:self.assertAlmostEqual(entry['weight'],.25)
        head=mapped_history(run,stencil)
        self.assertAlmostEqual(head[0]['pressure_head_m'],2*1+3*.25+4)
        self.assertAlmostEqual(head[1]['pressure_head_m'],2*1+3*.25+5)
        self.assertEqual(run,before)
        centre=probe_stencil(run,.5,.625)
        self.assertEqual([(e['column'],e['layer'],e['weight']) for e in centre['entries']],[(0,1,1.)])

    def test_stencils_reject_outside_bounds_stale_grid_and_async_times(self):
        run=grid();stencil=probe_stencil(run,1.,.25)
        with self.assertRaises(ValueError):probe_stencil(run,1.,.8)
        with self.assertRaises(ValueError):mapped_history(grid(2),stencil)
        bad=copy.deepcopy(run);bad['histories'][1][1]['time_h']=1.1
        with self.assertRaises(ValueError):mapped_history(bad,stencil)
        bad=copy.deepcopy(stencil);bad['entries'][0]['weight']=-.25
        with self.assertRaises(ValueError):mapped_history(run,bad)

    def test_projection_preserves_affine_heads_and_volume_integrated_theta(self):
        fine,coarse=grid(2),grid();before=copy.deepcopy(fine)
        projected=vertical_projection(fine,coarse)
        stencil=probe_stencil(coarse,1.,.25)
        a,b=mapped_history(fine,probe_stencil(fine,1.,.25)),mapped_history(projected,stencil)
        for x,y in zip(a,b):self.assertAlmostEqual(x['pressure_head_m'],y['pressure_head_m'])
        for k in range(2):
            a=sum(sum(c[k]['theta']) for c in fine['histories'])*fine['cell_height_m']
            b=sum(sum(c[k]['theta']) for c in projected['histories'])*projected['cell_height_m']
            self.assertAlmostEqual(a,b)
        self.assertNotIn('state',projected)
        self.assertNotIn('water_storage_m3',projected['histories'][0][0])
        self.assertEqual(fine,before)

    def test_projection_rejects_shifted_domain_missing_columns_and_changed_times(self):
        for kind in ('height','count','columns','time'):
            fine,coarse=grid(2),grid()
            if kind=='height':coarse['surface_elevation_m'][1]+=.1
            if kind=='count':coarse['column_cells'][1]=1
            if kind=='columns':fine['histories'].pop()
            if kind=='time':fine['histories'][1][1]['time_h']=2.
            with self.subTest(kind=kind),self.assertRaises(ValueError):vertical_projection(fine,coarse)

    def test_crossing_returns_brackets_and_keeps_absence_initial_and_recrossing(self):
        series=[{'time_h':i/12,'theta':v} for i,v in enumerate((.1,.2,.15,.3))]
        self.assertEqual(first_upward_bracket(series,.2)['bracket_h'],[0,1/12])
        self.assertEqual(first_upward_bracket(series,.4)['state'],'not_reached')
        self.assertEqual(first_upward_bracket(series,.05)['state'],'already_above_at_start')
        bad=copy.deepcopy(series);bad[1]['time_h']=0
        with self.assertRaises(ValueError):first_upward_bracket(bad,.2)

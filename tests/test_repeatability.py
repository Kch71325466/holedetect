"""Regression tests for four-view optical reference and circular pose estimation."""
from pathlib import Path
import copy
import sys
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'app'))
from pipe_alignment import inspect_pipe
from tube_unwrap.geometry import BodyGeometry
from tube_unwrap.ring_alignment import RingAlignment, ProjectionReference


def pattern(offsets):
    holes=[]
    for (x,y),offset in zip([(420,1950),(614,1250),(632,6500),(280,5600),(181,5010),(429,4020)], offsets):
        x += offset
        holes.append(dict(center=[x,y],score=.96,area=1600,contours=[[[x-20,y-20],[x+20,y-20],[x+20,y+20],[x-20,y+20]]]))
    return dict(width=1152,height=7500,holes=holes,cut_x=0)


class RepeatabilityTests(unittest.TestCase):
    def test_camera_motion_uses_reference_width_but_tracks_axis(self):
        ref=ProjectionReference('station',1536,1792,(1532,1153,764,368),.092,(442,436,468,461))
        ring=RingAlignment((1532,1156,775,372),.098,-1,2.8,(.7,)*4)
        y=np.arange(4000,dtype=np.float32)
        bodies=[]
        for d in ref.diameters:
            center=920+y*.004
            rad=d/2+2*np.cos(y/8)
            bodies.append(BodyGeometry(center-rad,center+rad,100,3900,np.array([100,0,0,0]),np.array([3900,0,0,0])))
        profiles,adapted,widths=ref.apply(ring,bodies,1536,[1792]*4)
        self.assertEqual(adapted.phases,ref.phases)
        axis,radius=profiles[0].projection_profile
        self.assertEqual(axis.dtype,np.float32)
        self.assertTrue(np.all(radius==221))
        self.assertAlmostEqual(float(axis[2800]-axis[1200]),6.4,places=2)
        self.assertIsNone(bodies[0].projection_profile)
        self.assertIsNone(ref.apply(ring,bodies,1536,[1600]*4))
        self.assertIsNone(ref.apply(ring,bodies,1152,[1792]*4))
        wrong=RingAlignment((1532,360,765,1139),.098,1,2.8,(.7,)*4)
        self.assertIsNone(ref.apply(wrong,bodies,1536,[1792]*4))
        wrong=RingAlignment((1532,1156,775,372),.098,-1,2.8,(.7,.2,.7,.7))
        self.assertIsNone(ref.apply(wrong,bodies,1536,[1792]*4))
        wrong=RingAlignment((1532,1156,804,372),.098,-1,2.8,(.7,)*4)
        self.assertIsNone(ref.apply(wrong,bodies,1536,[1792]*4))
        bodies[1].right[:] -= 38
        self.assertIsNone(ref.apply(ring,bodies,1536,[1792]*4))

    def test_one_sided_flank_dropout_does_not_pull_reference_axis(self):
        ref = ProjectionReference('station', 1536, 1792, (1532, 1153, 764, 368), .092, (442, 436, 468, 461))
        ring = RingAlignment((1532, 1156, 775, 372), .098, -1, 2.8, (.7,) * 4)
        y = np.arange(4000, dtype=np.float32)
        center = 920 + y * .004
        bodies = []
        for idx, d in enumerate(ref.diameters):
            left = (center - d / 2).copy()
            right = (center + d / 2).copy()
            if idx == 3:
                # Simulate a local inward notch on one flank (as in cam_270/cam_180 glare/stain).
                left[1400:1550] += 18.0
            bodies.append(BodyGeometry(left, right, 100, 3900, np.array([100, 0, 0, 0]), np.array([3900, 0, 0, 0])))
        profiles, _, _ = ref.apply(ring, bodies, 1536, [1792] * 4)
        axis, _ = profiles[3].projection_profile
        self.assertLess(float(np.max(np.abs(axis[1350:1600] - center[1350:1600]))), 0.5)

    def test_illumination_jitter_does_not_change_pose_consensus(self):
        # Six complete, unique correspondences. Tiny changes used to drop one
        # point from the cluster and change the median of the remaining five.
        nominal = pattern([0]*6)
        for delta in ([-.67,1.05,-6.8,-5.92,-1.68,.14],[-.84,1.07,-7.07,-5.95,-1.52,.37]):
            v = inspect_pipe(nominal,pattern(delta),{'position_pct':.5})
            self.assertEqual(v['status'],'pass',v['reason'])
            self.assertEqual(v['alignment']['inliers'],6)

    def test_single_shift_is_still_a_defect_on_either_side_of_wrap(self):
        for offset in [-6,6,-15,15]:
            for k in range(6):
                deltas=[0]*6;deltas[k]=offset
                v=inspect_pipe(pattern([0]*6),pattern(deltas),{'position_pct':.5})
                self.assertEqual(v['status'],'fail')
                self.assertTrue(any(f['kind']=='shifted' and f['template_index']==k+1 for f in v['findings']))

    def test_missing_extra_and_mixed_templates_fail(self):
        nominal=pattern([0]*6);missing=copy.deepcopy(nominal);missing['holes'].pop()
        extra=copy.deepcopy(nominal);extra['holes'].append(pattern([180])["holes"][0]);mixed=pattern([80,35,-30,-60,100,-190])
        for sample in [missing,extra,mixed]:
            self.assertEqual(inspect_pipe(nominal,sample,{'position_pct':.5})['status'],'fail')


if __name__=='__main__':
    unittest.main()

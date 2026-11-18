import os
from glob import glob

from inkex.tester import ComparisonMixin, TestCase
from inkex.tester.inx import InxMixin

from applytransform import ApplyTransform


class TestApplyTransform(ComparisonMixin, TestCase):
    compare_file = "svg/applytransform.svg"
    effect_class = ApplyTransform
    comparisons = [()]
    # the sample has strokes under non-uniform scale, which warn
    stderr_protect = False


class TestApplyTransformInx(InxMixin, TestCase):
    def test_inx_file(self):
        for inx_file in glob(os.path.join(self._testdir(), "..", "*.inx")):
            self.assertInxIsGood(inx_file)

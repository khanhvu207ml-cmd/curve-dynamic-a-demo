import unittest
from curve_abm.statistics import bootstrap_mean,paired_differences,g_metrics,delta_y,fill_rate


class StatisticsTests(unittest.TestCase):
    def test_min_and_endpoint_are_different(self):
        self.assertEqual(g_metrics([0,-.02,-.01]),(-.02,-.01))

    def test_y_sign_and_fill_denominator(self):
        self.assertEqual(delta_y(900,850),50)
        self.assertEqual(fill_rate(10,6),.6)
        with self.assertRaises(ValueError):
            fill_rate(6,10)

    def test_bootstrap_pairs_and_missing_run(self):
        differences=paired_differences({10:2,11:4,12:6},{10:1,11:2,12:3})
        self.assertEqual(differences,[1,2,3])
        result=bootstrap_mean(differences)
        self.assertEqual(result['mean'],2)
        self.assertEqual(result,bootstrap_mean(differences))
        self.assertEqual(result['bootstrap_repetitions'],10000)
        with self.assertRaises(ValueError):
            paired_differences({10:2},{11:1})


if __name__=='__main__':
    unittest.main()

import unittest

from bkitevsim.models.queueing import MM1Station
from tests.queue_models.queue_test_support import run_queue_model_test


class MM1Test(unittest.TestCase):
    def test_mm1_station(self):
        run_queue_model_test(
            self,
            MM1Station,
            kendall="M/M/1",
            arrival_rate=0.5,
            mean_service=1.0,
            servers=1,
            capacity=float("inf"),
            station_params={},
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)

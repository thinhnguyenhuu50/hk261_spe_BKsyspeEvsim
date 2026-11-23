import unittest

from bkitevsim.models.queueing import MM1KStation
from tests.queue_models.queue_test_support import run_queue_model_test


class MM1KTest(unittest.TestCase):
    def test_mm1k_station(self):
        run_queue_model_test(
            self,
            MM1KStation,
            kendall="M/M/1/K",
            arrival_rate=0.8,
            mean_service=1.0,
            servers=1,
            capacity=1,
            station_params={"capacity": 1},
        )

    def test_mm1k_station_with_waiting_room(self):
        run_queue_model_test(
            self,
            MM1KStation,
            kendall="M/M/1/K",
            arrival_rate=0.8,
            mean_service=1.0,
            servers=1,
            capacity=5,
            station_params={"capacity": 5},
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)

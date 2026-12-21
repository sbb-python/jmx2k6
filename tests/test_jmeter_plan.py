import unittest
import xml.etree.ElementTree as ET
from pathlib import Path


PLAN_PATH = (
    Path(__file__).parents[1]
    / "pulsecheck"
    / "scripts"
    / "jmeter-basics-local.jmx"
)


class JMeterLearningPlanTests(unittest.TestCase):
    def test_plan_is_bounded_and_targets_loopback(self) -> None:
        root = ET.parse(PLAN_PATH).getroot()
        thread_group = root.find(".//ThreadGroup")
        self.assertIsNotNone(thread_group)
        assert thread_group is not None
        self.assertEqual(
            thread_group.findtext("stringProp[@name='ThreadGroup.num_threads']"),
            "3",
        )
        self.assertEqual(
            thread_group.findtext("stringProp[@name='ThreadGroup.ramp_time']"),
            "3",
        )
        self.assertEqual(
            thread_group.findtext(
                "elementProp[@name='ThreadGroup.main_controller']/"
                "stringProp[@name='LoopController.loops']"
            ),
            "2",
        )

        sampler = root.find(".//HTTPSamplerProxy")
        self.assertIsNotNone(sampler)
        assert sampler is not None
        self.assertEqual(
            sampler.findtext("stringProp[@name='HTTPSampler.domain']"),
            "127.0.0.1",
        )
        self.assertEqual(
            sampler.findtext("stringProp[@name='HTTPSampler.port']"),
            "8080",
        )
        self.assertEqual(
            sampler.findtext("stringProp[@name='HTTPSampler.path']"),
            "/health",
        )

        timer = root.find(".//ConstantTimer")
        self.assertIsNotNone(timer)
        assert timer is not None
        self.assertEqual(
            timer.findtext("stringProp[@name='ConstantTimer.delay']"),
            "1000",
        )


if __name__ == "__main__":
    unittest.main()

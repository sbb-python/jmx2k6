import unittest
from xml.etree import ElementTree

from pulsecheck.plan_builder import build_plan_exports
from pulsecheck.schemas import PlanExportRequest


class PlanBuilderTests(unittest.TestCase):
    def test_exports_bounded_plan_to_valid_jmeter_xml_and_k6_script(self) -> None:
        plan = PlanExportRequest(
            name='Local <health> & "check"',
            virtual_users=2,
            duration_seconds=15,
            timer_delay_ms=750,
            expected_status_code=204,
        )

        exports = build_plan_exports(plan)
        document = ElementTree.fromstring(exports.jmeter_source)

        self.assertEqual(document.find(".//TestPlan").get("testname"), plan.name)
        self.assertEqual(
            document.findtext(".//stringProp[@name='ThreadGroup.num_threads']"),
            "2",
        )
        self.assertEqual(
            document.findtext(".//stringProp[@name='ThreadGroup.duration']"),
            "15",
        )
        self.assertEqual(
            document.findtext(".//stringProp[@name='ConstantTimer.delay']"),
            "750",
        )
        self.assertEqual(
            document.findtext(".//stringProp[@name='expected-status']"),
            "204",
        )
        self.assertEqual(
            document.findtext(".//HTTPSamplerProxy/stringProp[@name='HTTPSampler.domain']"),
            "127.0.0.1",
        )
        self.assertIn("http://127.0.0.1:8080/health", exports.k6_source)
        self.assertIn('plan: "Local <health> & \\"check\\""', exports.k6_source)
        self.assertIn('vus: Number(__ENV.VUS || "2")', exports.k6_source)
        self.assertIn('duration: __ENV.DURATION || "15s"', exports.k6_source)
        self.assertIn("res.status === 204", exports.k6_source)
        self.assertEqual(exports.file_name, "Local-health-check")

    def test_plan_name_must_not_be_blank(self) -> None:
        with self.assertRaises(ValueError):
            PlanExportRequest(
                name="  ",
                virtual_users=1,
                duration_seconds=5,
                timer_delay_ms=1000,
                expected_status_code=200,
            )

    def test_scenario_values_remain_bounded(self) -> None:
        with self.assertRaises(ValueError):
            PlanExportRequest(
                name="Too many users",
                virtual_users=51,
                duration_seconds=5,
                timer_delay_ms=1000,
                expected_status_code=200,
            )


if __name__ == "__main__":
    unittest.main()

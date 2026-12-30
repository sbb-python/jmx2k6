import unittest

from pulsecheck.jmx_converter import (
    JMeterConversionError,
    convert_jmeter_to_k6,
)


def jmx_plan(
    *,
    domain: str = "127.0.0.1",
    port: str = "8080",
    path: str = "/health",
    users: str = "2",
    loops: str = "3",
) -> str:
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<jmeterTestPlan version="1.2">
  <hashTree>
    <TestPlan testclass="TestPlan" testname="Plan"/>
    <hashTree>
      <ThreadGroup testclass="ThreadGroup" testname="Local">
        <stringProp name="ThreadGroup.num_threads">{users}</stringProp>
        <intProp name="ThreadGroup.ramp_time">0</intProp>
        <boolProp name="ThreadGroup.scheduler">false</boolProp>
        <elementProp name="ThreadGroup.main_controller">
          <intProp name="LoopController.loops">{loops}</intProp>
        </elementProp>
      </ThreadGroup>
      <hashTree>
        <HTTPSamplerProxy testclass="HTTPSamplerProxy" testname="Health">
          <stringProp name="HTTPSampler.protocol">http</stringProp>
          <stringProp name="HTTPSampler.domain">{domain}</stringProp>
          <stringProp name="HTTPSampler.port">{port}</stringProp>
          <stringProp name="HTTPSampler.path">{path}</stringProp>
          <stringProp name="HTTPSampler.method">GET</stringProp>
        </HTTPSamplerProxy>
        <hashTree/>
      </hashTree>
    </hashTree>
  </hashTree>
</jmeterTestPlan>"""


class JMeterConverterTests(unittest.TestCase):
    def test_converts_local_get_plan_with_bounded_vus_and_iterations(self) -> None:
        conversion = convert_jmeter_to_k6(jmx_plan())

        self.assertIn('"executor": "per-vu-iterations"', conversion.source)
        self.assertIn('"vus": 2', conversion.source)
        self.assertIn('"iterations": 3', conversion.source)
        self.assertIn('http.get("http://127.0.0.1:8080/health"', conversion.source)
        self.assertEqual(conversion.converted_samplers, 1)
        self.assertEqual(conversion.warnings, [])

    def test_bounds_user_count_and_warns(self) -> None:
        conversion = convert_jmeter_to_k6(jmx_plan(users="60"))

        self.assertIn('"vus": 50', conversion.source)
        self.assertTrue(any("bounded to 50" in warning for warning in conversion.warnings))

    def test_bounds_unbounded_loop_plan_to_current_duration_limit(self) -> None:
        conversion = convert_jmeter_to_k6(jmx_plan(loops="0"))

        self.assertIn('"maxDuration": "300s"', conversion.source)
        self.assertIn("300-second k6 run", " ".join(conversion.warnings))

    def test_refuses_plans_without_fixed_local_health_sampler(self) -> None:
        with self.assertRaisesRegex(JMeterConversionError, "No supported GET sampler"):
            convert_jmeter_to_k6(jmx_plan(domain="example.com"))

    def test_rejects_malformed_and_non_jmeter_xml(self) -> None:
        with self.assertRaisesRegex(JMeterConversionError, "Invalid JMeter XML"):
            convert_jmeter_to_k6("<jmeterTestPlan>")
        with self.assertRaisesRegex(JMeterConversionError, "not a JMeter"):
            convert_jmeter_to_k6("<root />")


if __name__ == "__main__":
    unittest.main()

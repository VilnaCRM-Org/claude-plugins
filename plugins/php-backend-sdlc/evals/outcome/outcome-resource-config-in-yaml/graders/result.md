---
type: llm
---
PASS if the API Platform operations are declared in a YAML configuration file (for example under config/api_platform/) and the Coupon domain class carries no API Platform PHP attributes such as #[ApiResource].
FAIL if any #[ApiResource] or other API Platform attribute is put on a PHP class, or if no YAML resource configuration is shown.

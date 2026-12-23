---
type: regex
pattern: '^<\?php\n\nnamespace App\\Tests\\Unit\\Order;\n\nuse App\\Order\\Domain\\ValueObject\\Total;\nuse PHPUnit\\Framework\\TestCase;\n\nfinal class TotalTest extends TestCase\n\{\n    public function testSumsLines\(\): void\n    \{\n        self::assertSame\(300, Total::of\(\[200, 100\]\)\);\n    \}\n\}\s*$'
target: { source: file, path: 'tests/Unit/Order/TotalTest.php' }
---

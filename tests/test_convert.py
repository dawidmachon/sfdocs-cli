"""Converter tests using synthetic fixtures (no third-party content)."""
from __future__ import annotations

import unittest

from sfdocs.convert import dita_to_markdown, help_xhtml_to_markdown, lwr_html_to_markdown

DITA = """<div class="body conbody">
<h1 class="helpHead1">Test Object</h1>
<p>Represents a <strong>test</strong> object with <span class="parmname">FieldName</span>.</p>
<div class="box message info"><span class="title">Note</span><p>Be careful.</p></div>
<pre class="codeblock brush:java">System.debug('hi');</pre>
<table class="featureTable"><thead><tr><th>Name</th><th>Type</th></tr></thead>
<tbody><tr><td>Id</td><td>string</td></tr><tr><td>Name</td><td><a href="other.htm">string</a></td></tr></tbody></table>
<ul class="bulletList"><li>one</li><li>two</li></ul>
</div>"""

HELP_XHTML = """<html><body>
<ol class="slds-breadcrumb"><li><a href="/">Home</a></li></ol>
<h1 id="x">Limits</h1>
<p>Hard limits <code>cannot</code> be exceeded.</p>
<div class="slds-box slds-theme_shade"><span class="slds-text-title_caps">Note</span>
<p>Some caveat.</p></div>
<table><thead><tr><th>A</th><th>B</th></tr></thead><tbody><tr><td>1</td><td>2</td></tr></tbody></table>
</body></html>"""

LWR = """<doc-content-layout class="x">
<h1 id="t">Page Title</h1>
<p>Intro text.</p>
<doc-heading header="Section" aria-level="2"></doc-heading>
<dx-code-block language="js" code-block="let x = 1;"></dx-code-block>
<doc-content-callout header="Warning"><p>Careful.</p></doc-content-callout>
</doc-content-layout>"""


class TestDita(unittest.TestCase):
    def test_full_conversion(self):
        md = dita_to_markdown(DITA, "https://example.com/docs/guide/", "Test Object")
        self.assertIn("# Test Object", md)
        self.assertIn("**test**", md)
        self.assertIn("`FieldName`", md)
        self.assertIn("> **Note:** Be careful.", md)
        self.assertIn("```java\nSystem.debug('hi');\n```", md)
        self.assertIn("| Name | Type |", md)
        self.assertIn("| Id | string |", md)
        self.assertIn("[string](https://example.com/docs/guide/other.htm)", md)
        self.assertIn("- one\n- two", md)

    def test_title_dedup(self):
        md = dita_to_markdown(
            '<h1 class="helpHead1">Same</h1><p>x</p>',
            "https://example.com/", "Same")
        self.assertEqual(md.count("# Same"), 1)

    def test_empty(self):
        self.assertEqual(dita_to_markdown("", "https://example.com/", "T"), "")


class TestHelpXhtml(unittest.TestCase):
    def test_full_conversion(self):
        md = help_xhtml_to_markdown(HELP_XHTML, "Limits")
        self.assertNotIn("Home", md)                       # breadcrumb removed
        self.assertIn("# Limits", md)
        self.assertIn("`cannot`", md)
        self.assertIn("> **Note:** Some caveat.", md)
        self.assertIn("| A | B |", md)
        self.assertIn("| 1 | 2 |", md)


class TestLwr(unittest.TestCase):
    def test_full_conversion(self):
        md = lwr_html_to_markdown(LWR, "https://example.com/docs/a/b/")
        self.assertIn("# Page Title", md)
        self.assertIn("## Section", md)
        self.assertIn("```js\nlet x = 1;\n```", md)
        self.assertIn("> **Warning:** Careful.", md)

    def test_no_content_layout(self):
        self.assertEqual(lwr_html_to_markdown("<html><body>shell</body></html>",
                                              "https://example.com/"), "")


if __name__ == "__main__":
    unittest.main()

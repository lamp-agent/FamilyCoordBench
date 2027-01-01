"""Keep attribution and the software permission notice with single-file exports."""

from html import escape

MIT = """MIT License

Copyright (c) 2026 FamilyCoordBench contributors

Permission is hereby granted, free of charge, to any person obtaining a copy of this software and
associated documentation files (the "Software"), to deal in the Software without restriction, including
without limitation the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is furnished to do so, subject to the
following conditions:

The above copyright notice and this permission notice shall be included in all copies or substantial
portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT
LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO
EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER
IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE
USE OR OTHER DEALINGS IN THE SOFTWARE.
"""


def notice():
    terms = "".join(f"<p>{escape(p, quote=False)}</p>" for p in MIT.strip().split("\n\n"))
    return (
        '<details class="attribution"><summary>Licensing · <span lang="zh-CN">许可与署名</span></summary>'
        '<p lang="en">FamilyCoordBench contributors · Software under MIT. Project data, text and charts '
        'under CC BY 4.0. Credit the source and indicate changes when reusing content.</p>'
        '<p lang="zh-CN">程序采用 MIT 许可。项目数据、文档和图表采用 CC BY 4.0。使用时请注明作者和来源，并说明所做的修改。</p>'
        '<p><code>github.com/<wbr>lamp-agent/<wbr>FamilyCoordBench</code><br>'
        '<code>creativecommons.org/<wbr>licenses/<wbr>by/<wbr>4.0/</code></p>'
        f'<div lang="en">{terms}</div></details>'
    )

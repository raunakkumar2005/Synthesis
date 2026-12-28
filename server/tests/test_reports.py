from server.reports.fallback import build_digest
from server.reports.latex import bibitem, escape, prose, report_to_latex
from server.reports.metrics import build_metrics


def test_metrics_do_not_credit_unassessed_sources(sources):
    metrics = build_metrics(sources, 1.0)
    assert metrics["sourcesNotAssessed"] == 3 and metrics["sourcesSupported"] == 0
    assert metrics["sourcesFullText"] == 0


def test_latex_citations_and_escaping():
    assert prose("50% rise [s1], [s2; s3] in A_b") == r"50\% rise \cite{s1,s2,s3} in A\_b"
    assert prose("see [citation needed] [note]") == "see [citation needed] [note]"


def test_latex_handles_unicode():
    assert escape("amyloid-β −5\u202f°C naïve x²") == r"amyloid-$\beta$ $-$5 °C naïve x²"
    assert escape("睡") == r"\otherscript{睡}"


def test_latex_urls_are_not_corrupted():
    item = bibitem({"id": "s1", "title": "A & B", "url": "https://a.org/x_y%20z?q=1#f"})
    assert item == r"\bibitem{s1} A \& B. \url{https://a.org/x_y%20z?q=1#f}"
    assert r"\url{https://a.org/%7D%5Cinput%7Bx%7D}" in bibitem({"id": "s1", "title": "T", "url": r"https://a.org/}\input{x}"})
    assert r"\url" not in bibitem({"id": "s1", "title": "T", "url": "local://document"})


def test_digest_and_empty_reports_export(sources):
    for report in (build_digest("q", sources), build_digest("q", [])):
        tex = report_to_latex({**report, "title": "q", "references": []})
        assert tex.rstrip().endswith(r"\end{document}")
        assert r"\section{Background}" not in tex

from setuptools import setup

setup(
    name="safenote",
    version="1.0.0",
    description="CLI tool to generate YC SAFE (Simple Agreement for Future Equity) note PDFs",
    package_dir={"": "src"},
    py_modules=["safenote_pdf", "signwell_send"],
    scripts=["src/safenote", "src/signwell"],
    install_requires=[
        "python-docx>=1.0",
        "reportlab>=4.0",
        "PyYAML>=6.0",
    ],
    data_files=[("templates", ["templates/discount.docx", "templates/mfn.docx", "templates/valuation_cap.docx"])],
    include_package_data=True,
    python_requires=">=3.8",
)

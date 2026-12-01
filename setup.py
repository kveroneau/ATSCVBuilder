from setuptools import find_namespace_packages, setup

setup(
    name="Products.ATSCVBuilder",
    version="0.1.0",
    description="Zope Product for managing CV data and generating/verifying ATS-safe .docx resumes",
    author="Kevin Veroneau",
    python_requires=">=3.9",
    packages=find_namespace_packages(include=["Products*"]),
    include_package_data=True,
    install_requires=[
        "setuptools",
        "python-docx",
        "Zope",
    ],
    zip_safe=False,
)

# ATS Compatible CV Builder

This is a Zope 6 compatible Product built using Gemini's AI.

This allows you to either self-host your CV locally on your network within a private Zope instance, or you can host it on a public Zope Instance, and either make the the CV itself public or not, using Zope permissions of course.

This **Zope Product** was built using assistance from Gemini during a heated moment, so it was built in haste.

I will ensure that it works as well, as I will be using this Zope Product myself to manage my CV, and to generate an ATS compatible `.docx` document using it.

It is very openly licensed under the **MIT License**, so feel free to use it however you please.

[Personal Blog Post](https://iamkevin.ca/blog-posts/announcing-ats-cv-builder)
[Personal Project Page](https://iamkevin.ca/projects/ats-cv-builder)

In the above personal project page on my website, you can find an installation video made via the critically aclaimed Asciinema, and a full-motion screen video capture of the Zope Product being used.

## Installation

This is a Python egg Compatible deployment, so you can either manually `pip install` this, or add it to a site's `requirements.txt` file:

`git+https://github.com/kveroneau/ATSCVBuilder.git#egg=Products.ATSCVBuilder`


**Eg: ** `pip install git+https://github.com/kveroneau/ATSCVBuilder.git#egg=Products.ATSCVBuilder`

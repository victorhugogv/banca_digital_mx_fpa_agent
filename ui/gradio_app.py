# -*- coding: utf-8 -*-
"""Wrapper de compatibilidad. Preferir: python app.py"""

from dotenv import load_dotenv

load_dotenv(override=True)

from app import demo  # noqa: E402

if __name__ == "__main__":
    demo.launch()
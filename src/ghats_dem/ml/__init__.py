"""ML comparison arm. Kept OUT of ghats_dem.maths on purpose: the Maths engine contains no machine learning.

These models exist only to answer one question: does the Maths engine match or beat standard ML on the same data, protocol and tuning budget?
"""
from ghats_dem.ml.model import ML_TECHNIQUES, MLModel  # noqa: F401

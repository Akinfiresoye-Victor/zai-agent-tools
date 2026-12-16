Rebuild

Remove-Item -Recurse -Force dist, build -ErrorAction SilentlyContinue
python -m build
twine check dist/*

#Test and upload
twine upload --repository testpypi dist/*
twine upload dist/*
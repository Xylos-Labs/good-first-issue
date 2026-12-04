fetch:
	python -m gfi.fetch

test:
	python -m unittest discover -s tests -v

.PHONY: fetch test

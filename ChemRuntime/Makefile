.PHONY: bootstrap doctor test demo ready
bootstrap:
	@scripts/bootstrap.sh
doctor:
	@./chem doctor
test:
	@./chem test
demo:
	@./chem demo
ready:
	@$(MAKE) bootstrap
	@$(MAKE) doctor
	@$(MAKE) test
	@$(MAKE) demo

from scripts.benchmark_one_click import summarize


def test_benchmark_includes_failures_and_unknowns():
    result=summarize([{'seconds':2,'status':'analyzed','all_usda':True},{'seconds':20,'status':'analyzed','all_usda':False},{'seconds':5,'status':'unknown'},{'seconds':15,'error':'timeout'}])
    assert result['successful_saved_meals']==2
    assert result['unknown_saved']==1
    assert result['failed_or_unverified']==1
    assert result['success_rate']==.5
    assert result['successful_within_15s']==1
    assert result['all_usda_saved_meals']==1
    assert result['p95_seconds']==20

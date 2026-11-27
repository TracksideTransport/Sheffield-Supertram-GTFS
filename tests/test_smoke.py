def test_package_imports():
    import supertram_gtfs  # noqa: F401
    from google.transit import gtfs_realtime_pb2  # noqa: F401

from qdrant_client import QdrantClient, models

from app.access import qdrant_access_filter

COLLECTION = "filter_probe"


def _client(tmp_path):
    client = QdrantClient(path=str(tmp_path / "qdrant"))
    client.create_collection(
        collection_name=COLLECTION,
        vectors_config={
            "dense": models.VectorParams(size=4, distance=models.Distance.COSINE)
        },
        sparse_vectors_config={
            "sparse": models.SparseVectorParams(modifier=models.Modifier.IDF)
        },
    )
    points = [
        ("handbook", "general", ["corporate_counsel", "litigation_counsel", "compliance_officer", "paralegal", "general_counsel"], "NONE"),
        ("nda", "contracts", ["corporate_counsel", "paralegal", "general_counsel"], "NONE"),
        ("falcon", "contracts", ["corporate_counsel", "general_counsel"], "MTR-017"),
        ("settlement", "litigation", ["litigation_counsel", "general_counsel"], "NONE"),
        ("meridian", "litigation", ["litigation_counsel", "general_counsel"], "MTR-031"),
        ("harbor", "compliance", ["compliance_officer", "general_counsel"], "MTR-023"),
        ("trademark", "ip", ["corporate_counsel", "litigation_counsel", "general_counsel"], "NONE"),
        ("novagen", "ip", ["litigation_counsel", "general_counsel"], "MTR-044"),
    ]
    client.upsert(
        collection_name=COLLECTION,
        points=[
            models.PointStruct(
                id=index,
                vector={
                    "dense": [0.2, 0.1, 0.0, 0.4],
                    "sparse": models.SparseVector(indices=[1, 8], values=[1.0, 1.0]),
                },
                payload={
                    "name": name,
                    "collection": collection,
                    "access_roles": roles,
                    "matter_id": matter_id,
                },
            )
            for index, (name, collection, roles, matter_id) in enumerate(points)
        ],
    )
    return client


def _visible(client, role, matters):
    access_filter = qdrant_access_filter(role, matters)
    response = client.query_points(
        collection_name=COLLECTION,
        prefetch=[
            models.Prefetch(
                query=[0.2, 0.1, 0.0, 0.4],
                using="dense",
                filter=access_filter,
                limit=20,
            ),
            models.Prefetch(
                query=models.SparseVector(indices=[1, 8], values=[1.0, 1.0]),
                using="sparse",
                filter=access_filter,
                limit=20,
            ),
        ],
        query=models.FusionQuery(fusion=models.Fusion.RRF),
        limit=20,
        with_payload=True,
    )
    return {point.payload["name"] for point in response.points}


def test_filter_is_applied_inside_hybrid_search(tmp_path):
    client = _client(tmp_path)
    paralegal = _visible(client, "paralegal", ["MTR-017"])
    assert paralegal == {"handbook", "nda"}

    nair = _visible(client, "corporate_counsel", ["MTR-031"])
    assert "falcon" not in nair
    assert "settlement" not in nair
    assert "nda" in nair

    rao = _visible(client, "corporate_counsel", ["MTR-017"])
    assert "falcon" in rao
    assert "novagen" not in rao

    bose = _visible(client, "compliance_officer", [])
    assert bose == {"handbook"}
    deshpande = _visible(client, "compliance_officer", ["MTR-023"])
    assert "harbor" in deshpande

    iyer = _visible(client, "litigation_counsel", ["MTR-044"])
    assert "novagen" in iyer
    assert "meridian" not in iyer
    khan = _visible(client, "litigation_counsel", ["MTR-031", "MTR-044"])
    assert {"meridian", "novagen", "settlement"} <= khan

    everyone = _visible(client, "general_counsel", ["*"])
    assert "falcon" in everyone and "harbor" in everyone and "meridian" in everyone
    client.close()

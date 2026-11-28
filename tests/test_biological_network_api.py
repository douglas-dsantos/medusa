from fastapi.testclient import TestClient


def node(client: TestClient, node_id: str, domain: str):
    return client.post('/biological-network/nodes', json={
        'node_id': node_id, 'label': node_id, 'node_type': 'protein',
        'organism_code': 'synthetic', 'domain_codes': [domain], 'synthetic': True
    })


def test_node_edge_graph_and_cross_domain(client):
    assert node(client, 'SYN-A', 'DOM-001').status_code == 201
    assert node(client, 'SYN-B', 'DOM-002').status_code == 201
    edge = client.post('/biological-network/edges', json={
        'edge_id': 'EDGE-AB', 'source_node_id': 'SYN-A', 'target_node_id': 'SYN-B',
        'relation_type': 'association', 'evidence_class': 'literature',
        'causal_status': 'association_only', 'source_type': 'doi',
        'source_reference': '10.1234/example'
    })
    assert edge.status_code == 201, edge.text
    graph = client.get('/biological-network/graph').json()
    assert len(graph['nodes']) == 2 and len(graph['edges']) == 1
    assert client.get('/biological-network/graph?domain_code=DOM-001').json()['edges'] == []


def test_association_cannot_be_marked_causal(client):
    node(client, 'SYN-C', 'DOM-001'); node(client, 'SYN-D', 'DOM-002')
    response = client.post('/biological-network/edges', json={
        'edge_id': 'EDGE-CD', 'source_node_id': 'SYN-C', 'target_node_id': 'SYN-D',
        'relation_type': 'association', 'evidence_class': 'literature',
        'causal_status': 'causal_supported', 'source_type': 'pmid', 'source_reference': '123456'
    })
    assert response.status_code == 422


def test_candidate_builder_never_executes_association(client):
    node(client, 'SYN-E', 'DOM-001'); node(client, 'SYN-F', 'DOM-002')
    client.post('/biological-network/edges', json={
        'edge_id': 'EDGE-EF', 'source_node_id': 'SYN-E', 'target_node_id': 'SYN-F',
        'relation_type': 'association', 'evidence_class': 'hypothesis',
        'causal_status': 'association_only', 'source_type': 'internal_reference',
        'source_reference': 'SYNTHETIC-TEST-001'
    })
    result = client.post('/biological-network/build-candidate', json=['EDGE-EF']).json()
    assert result['status'] == 'not_executable'
    assert result['candidate_edges'] == []
    assert 'kinetic law and rate parameters' in result['missing_requirements']


def test_node_ids_are_unique(client):
    assert node(client, 'SYN-UNIQUE', 'DOM-001').status_code == 201
    assert node(client, 'SYN-UNIQUE', 'DOM-001').status_code == 409

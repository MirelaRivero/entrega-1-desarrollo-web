const express = require('express');
const { ApolloServer } = require('apollo-server-express');
const { GraphQLError } = require('graphql');
const dotenv = require('dotenv');

dotenv.config({ path: '../.env' });

const { loadSecrets } = require('./vaultSecrets');

const PORT = process.env.PORT_GRAPHQL || 9004;
const MAX_QUERY_DEPTH = 4;
const MAX_QUERY_FIELDS = 40;

// Regla personalizada para rechazar consultas que excedan el límite de profundidad
function querySecurityRule(maxDepth, maxFields) {
    return function (context) {
        return {
            Document(node) {
                const fragments = {};
                for (const def of node.definitions) {
                    if (def.kind === 'FragmentDefinition') {
                        fragments[def.name.value] = def;
                    }
                }

                let totalFields = 0;
                function inspectSelectionSet(selectionSet, currentDepth, visitedFrags) {
                    if (!selectionSet) return;
                    if (currentDepth > maxDepth) {
                        context.reportError(
                            new GraphQLError(`Consulta rechazada: excede la profundidad máxima permitida (${maxDepth}).`)
                        );
                        return;
                    }
                    for (const selection of selectionSet.selections) {
                        if (selection.kind === 'Field') {
                            totalFields++;
                            if (totalFields > maxFields) {
                                context.reportError(
                                    new GraphQLError(`Consulta rechazada: excede la complejidad máxima permitida (${maxFields} campos/alias).`)
                                );
                                return;
                            }
                            if (selection.selectionSet) {
                                inspectSelectionSet(selection.selectionSet, currentDepth + 1, visitedFrags);
                            }
                        } else if (selection.kind === 'InlineFragment') {
                            inspectSelectionSet(selection.selectionSet, currentDepth, visitedFrags);
                        } else if (selection.kind === 'FragmentSpread') {
                            const fragName = selection.name.value;
                            if (visitedFrags.has(fragName)) {
                                context.reportError(new GraphQLError(`Fragmento cíclico detectado: ${fragName}`));
                                return;
                            }
                            const frag = fragments[fragName];
                            if (frag) {
                                const nextVisited = new Set(visitedFrags);
                                nextVisited.add(fragName);
                                inspectSelectionSet(frag.selectionSet, currentDepth, nextVisited);
                            }
                        }
                    }
                }

                for (const def of node.definitions) {
                    if (def.kind === 'OperationDefinition' && def.selectionSet) {
                        inspectSelectionSet(def.selectionSet, 1, new Set());
                    }
                }
            }
        };
    };
}

async function startServer() {
    const app = express();
    // Cargar secretos desde vault
    await loadSecrets('graphql');

    const GATEWAY_BACKEND_SECRET = process.env.GATEWAY_BACKEND_SECRET;
    const GRAPHQL_INTERNAL_SECRET = process.env.GRAPHQL_INTERNAL_SECRET;

    if (!GATEWAY_BACKEND_SECRET || !GRAPHQL_INTERNAL_SECRET) {
        throw new Error('Faltan GATEWAY_BACKEND_SECRET o GRAPHQL_INTERNAL_SECRET en .env');
    }

    const typeDefs = require('./schema');
    const resolvers = require('./resolvers');

    const server = new ApolloServer({
        typeDefs,
        resolvers,
        validationRules: [querySecurityRule(MAX_QUERY_DEPTH, MAX_QUERY_FIELDS)],
        context: ({ req }) => {
            const incomingSecret = req.headers['x-gateway-secret'] || '';
            if (incomingSecret !== GATEWAY_BACKEND_SECRET) {
                throw new GraphQLError('Acceso denegado: el GraphQL Gateway solo acepta llamadas del API Gateway.');
            }
            return {
                user: req.headers['x-authenticated-user'] || 'guest',
                roles: req.headers['x-authenticated-roles'] || ''
            };
        },
        introspection: false            
    });

    await server.start();
    server.applyMiddleware({ app, path: '/graphql' });

    app.listen(PORT, '127.0.0.1', () => {
        console.log(`GraphQL Gateway ejecutandose en http://127.0.0.1:${PORT}/graphql`);
    });
}

startServer().catch(error => console.error('Error al iniciar el servidor GraphQL:', error));
const express = require('express');
const { ApolloServer } = require('apollo-server-express');
const { GraphQLError } = require('graphql');
const dotenv = require('dotenv');

dotenv.config({ path: '../.env' });

const typeDefs = require('./schema');
const resolvers = require('./resolvers');

const PORT = process.env.PORT_GRAPHQL || 9004;
const GATEWAY_BACKEND_SECRET = process.env.GATEWAY_BACKEND_SECRET;
const INTERNAL_SERVICE_SECRET = process.env.INTERNAL_SERVICE_SECRET;
const MAX_QUERY_DEPTH = 4;

if (!GATEWAY_BACKEND_SECRET || !INTERNAL_SERVICE_SECRET) {
    throw new Error('Faltan GATEWAY_BACKEND_SECRET o INTERNAL_SERVICE_SECRET en .env');
}

// Regla personalizada para rechazar consultas que excedan el límite de profundidad
function depthLimitRule(maxDepth) {
    return function (context) {
        return {
            Document(node) {
                function checkDepth(selectionSet, currentDepth) {
                    if (!selectionSet) return;
                    if (currentDepth > maxDepth) {
                        context.reportError(
                            new GraphQLError(`Consulta rechazada: excede la profundidad máxima permitida (${maxDepth}).`)
                        );
                        return;
                    }
                    for (const selection of selectionSet.selections) {
                        if (selection.selectionSet) {
                            checkDepth(selection.selectionSet, currentDepth + 1);
                        }
                    }
                }
                for (const def of node.definitions) {
                    if (def.selectionSet) {
                        checkDepth(def.selectionSet, 1);
                    }
                }
            }
        };
    };
}

async function startServer() {
    const app = express();

    const server = new ApolloServer({
        typeDefs,
        resolvers,
        validationRules: [depthLimitRule(MAX_QUERY_DEPTH)],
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
const express = require('express');
const { ApolloServer } = require('apollo-server-express');
const { GraphQLError } = require('graphql');
const dotenv = require('dotenv');
const typeDefs = require('./schema');
const resolvers = require('./resolvers');

dotenv.config({ path: '../.env' });

const PORT = process.env.PORT_GRAPHQL || 9004;
const MAX_QUERY_DEPTH = 4;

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
        context: ({ req }) => ({
            user: req.headers['x-authenticated-user'] || 'guest',
            roles: req.headers['x-authenticated-roles'] || ''
        }),
        introspection: true, // Habilitar introspección para desarrollo
        playground: true, // Habilitar GraphQL Playground para desarrollo
    });

    await server.start();
    server.applyMiddleware({ app, path: '/graphql' });

    app.listen(PORT, () => {
        console.log(`GraphQL Gateway ejecutandose en http://localhost:${PORT}/graphql`);
    });
}

startServer().catch(error => console.error('Error al iniciar el servidor GraphQL:', error));
document.addEventListener("DOMContentLoaded", () => {
    const root = document.getElementById("dashboard-root");
    if (!root) {
        return;
    }

    const metricsUrl = root.dataset.metricsUrl;
    const updatedLabel = document.getElementById("dashboard-live-updated");
    const tbody = document.getElementById("dashboard-compras-tbody");

    const kpiMap = {
        total_eventos: document.getElementById("kpi-total-eventos"),
        total_compras: document.getElementById("kpi-total-compras"),
        compras_pendentes: document.getElementById("kpi-compras-pendentes"),
        compras_concluidas: document.getElementById("kpi-compras-concluidas"),
        pagamentos_aprovados: document.getElementById("kpi-pagamentos-aprovados"),
        pagamentos_recusados: document.getElementById("kpi-pagamentos-recusados"),
        ingressos_emitidos: document.getElementById("kpi-ingressos-emitidos"),
        compras_com_falhas: document.getElementById("kpi-compras-falhas"),
    };

    function atualizarKpis(metricas) {
        Object.entries(kpiMap).forEach(([chave, elemento]) => {
            if (elemento && metricas[chave] !== undefined) {
                elemento.textContent = metricas[chave];
            }
        });
    }

    function atualizarTabelaCompras(compras) {
        if (!tbody) {
            return;
        }
        tbody.replaceChildren();

        if (!compras || compras.length === 0) {
            const tr = document.createElement("tr");
            const td = document.createElement("td");
            td.colSpan = 9;
            td.className = "empty-state";
            td.textContent = "Nenhuma compra registrada até o momento.";
            tr.appendChild(td);
            tbody.appendChild(tr);
            return;
        }

        compras.forEach((compra) => {
            const tr = document.createElement("tr");

            const tdCodigo = document.createElement("td");
            const codeEl = document.createElement("code");
            codeEl.textContent = `${compra.codigo_curto}...`;
            tdCodigo.appendChild(codeEl);

            const tdCliente = document.createElement("td");
            tdCliente.textContent = compra.nome_cliente;

            const tdEvento = document.createElement("td");
            tdEvento.textContent = compra.evento_nome;

            const tdQtd = document.createElement("td");
            tdQtd.textContent = compra.quantidade;

            const tdValor = document.createElement("td");
            tdValor.textContent = `R$ ${compra.valor_total.replace(".", ",")}`;

            const tdPagamento = document.createElement("td");
            tdPagamento.textContent = compra.pagamento_resultado;

            const tdStatus = document.createElement("td");
            const badge = document.createElement("span");
            badge.className = `badge badge-compra-${compra.status.toLowerCase()}`;
            badge.textContent = compra.status_display;
            tdStatus.appendChild(badge);

            const tdCriado = document.createElement("td");
            tdCriado.textContent = compra.criado_em;

            const tdAcoes = document.createElement("td");
            const link = document.createElement("a");
            link.href = compra.url_detalhe;
            link.className = "btn btn-sm btn-outline";
            link.textContent = "Acompanhar";
            tdAcoes.appendChild(link);

            tr.append(
                tdCodigo,
                tdCliente,
                tdEvento,
                tdQtd,
                tdValor,
                tdPagamento,
                tdStatus,
                tdCriado,
                tdAcoes
            );
            tbody.appendChild(tr);
        });
    }

    async function atualizarDashboard() {
        try {
            const response = await fetch(metricsUrl, { cache: "no-store" });
            if (!response.ok) {
                return;
            }
            const data = await response.json();
            atualizarKpis(data.metricas);
            atualizarTabelaCompras(data.compras);
            if (updatedLabel && data.atualizado_em) {
                updatedLabel.textContent = `Última atualização: ${data.atualizado_em}`;
            }
        } catch (_err) {
            // Mantém polling ativo em falhas transitórias
        }
    }

    setInterval(atualizarDashboard, 2000);
});

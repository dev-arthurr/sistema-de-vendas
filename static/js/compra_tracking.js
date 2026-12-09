document.addEventListener("DOMContentLoaded", () => {
    const tracker = document.getElementById("compra-tracker");
    if (!tracker) {
        return;
    }

    const statusUrl = tracker.dataset.statusUrl;
    let finalizado = tracker.dataset.finalizado === "true";

    const liveDot = document.getElementById("live-dot");
    const liveStatusText = document.getElementById("live-status-text");
    const liveUpdatedAt = document.getElementById("live-updated-at");
    const statusBadge = document.getElementById("compra-status-badge");
    const statusAlert = document.getElementById("compra-status-alert");

    const stepPagamento = document.getElementById("step-pagamento");
    const stepPagamentoText = document.getElementById("step-pagamento-text");
    const stepIngressos = document.getElementById("step-ingressos");
    const stepIngressosText = document.getElementById("step-ingressos-text");
    const stepConfirmacao = document.getElementById("step-confirmacao");
    const stepConfirmacaoText = document.getElementById("step-confirmacao-text");

    const ingressosSection = document.getElementById("ingressos-section");
    const ingressosTbody = document.getElementById("ingressos-tbody");
    const notificacaoSection = document.getElementById("notificacao-section");
    const notificacaoMeta = document.getElementById("notificacao-meta");
    const notificacaoMensagem = document.getElementById("notificacao-mensagem");
    const errosSection = document.getElementById("erros-section");
    const errosTbody = document.getElementById("erros-tbody");

    let timerId = null;

    function setStepState(element, state) {
        if (!element) {
            return;
        }
        element.classList.remove("order-step-active", "order-step-done", "order-step-error");
        if (state) {
            element.classList.add(state);
        }
    }

    function atualizarStepper(status) {
        if (status === "PAGAMENTO_RECUSADO" || status === "ERRO") {
            setStepState(stepPagamento, "order-step-error");
            stepPagamentoText.textContent = status === "PAGAMENTO_RECUSADO" ? "Recusado" : "Erro";
            setStepState(stepIngressos, "");
            stepIngressosText.textContent = "Interrompido";
            setStepState(stepConfirmacao, "");
            stepConfirmacaoText.textContent = "Não enviada";
            return;
        }

        if (status === "AGUARDANDO_PAGAMENTO" || status === "PROCESSANDO_PAGAMENTO") {
            setStepState(stepPagamento, "order-step-active");
            stepPagamentoText.textContent = status === "AGUARDANDO_PAGAMENTO" ? "Na fila" : "Processando";
            setStepState(stepIngressos, "");
            stepIngressosText.textContent = "Aguardando";
            setStepState(stepConfirmacao, "");
            stepConfirmacaoText.textContent = "Pendente";
            return;
        }

        setStepState(stepPagamento, "order-step-done");
        stepPagamentoText.textContent = "Aprovado";

        if (status === "PAGAMENTO_APROVADO" || status === "EMITINDO_INGRESSOS") {
            setStepState(stepIngressos, "order-step-active");
            stepIngressosText.textContent = status === "EMITINDO_INGRESSOS" ? "Emitindo" : "Na fila";
            setStepState(stepConfirmacao, "");
            stepConfirmacaoText.textContent = "Pendente";
            return;
        }

        setStepState(stepIngressos, "order-step-done");
        stepIngressosText.textContent = "Emitidos";

        if (status === "AGUARDANDO_NOTIFICACAO") {
            setStepState(stepConfirmacao, "order-step-active");
            stepConfirmacaoText.textContent = "Enviando";
            return;
        }

        if (status === "CONCLUIDO") {
            setStepState(stepConfirmacao, "order-step-done");
            stepConfirmacaoText.textContent = "Concluído";
        }
    }

    function atualizarAlerta(data) {
        if (!statusAlert) {
            return;
        }
        statusAlert.className = "alert hidden";
        statusAlert.textContent = "";

        if (data.status === "PAGAMENTO_RECUSADO") {
            statusAlert.className = "alert alert-warning";
            statusAlert.textContent = data.reserva_devolvida
                ? "Pagamento recusado. Os ingressos reservados foram devolvidos à disponibilidade do evento."
                : "Pagamento recusado.";
        } else if (data.status === "ERRO") {
            statusAlert.className = "alert alert-error";
            statusAlert.textContent =
                "Não foi possível concluir o processamento após as tentativas automáticas.";
        }
    }

    function atualizarIngressos(ingressos) {
        if (!ingressos || ingressos.length === 0) {
            return;
        }

        ingressosTbody.replaceChildren();
        ingressos.forEach((item) => {
            const tr = document.createElement("tr");

            const tdSeq = document.createElement("td");
            tdSeq.textContent = item.numero_sequencial;

            const tdCodigo = document.createElement("td");
            const codeEl = document.createElement("code");
            codeEl.textContent = item.codigo;
            tdCodigo.appendChild(codeEl);

            if (navigator.clipboard) {
                const copyBtn = document.createElement("button");
                copyBtn.type = "button";
                copyBtn.className = "btn btn-sm btn-outline btn-copy";
                copyBtn.textContent = "Copiar";
                copyBtn.addEventListener("click", () => {
                    navigator.clipboard.writeText(item.codigo).then(() => {
                        copyBtn.textContent = "Copiado";
                        setTimeout(() => {
                            copyBtn.textContent = "Copiar";
                        }, 1500);
                    });
                });
                tdCodigo.appendChild(copyBtn);
            }

            const tdCliente = document.createElement("td");
            tdCliente.textContent = item.nome_cliente;

            const tdEmitido = document.createElement("td");
            tdEmitido.textContent = item.emitido_em;

            const tdStatus = document.createElement("td");
            const badge = document.createElement("span");
            badge.className = "badge badge-success";
            badge.textContent = item.status_display;
            tdStatus.appendChild(badge);

            tr.append(tdSeq, tdCodigo, tdCliente, tdEmitido, tdStatus);
            ingressosTbody.appendChild(tr);
        });

        ingressosSection.classList.remove("hidden");
    }

    function atualizarNotificacao(notificacao) {
        if (!notificacao) {
            return;
        }

        notificacaoMeta.replaceChildren();
        const prefix = document.createTextNode("Destinatário: ");
        const strongDest = document.createElement("strong");
        strongDest.textContent = notificacao.destinatario;
        const mid = document.createTextNode(" • Status: ");
        const badge = document.createElement("span");
        badge.className = "badge badge-success";
        badge.textContent = notificacao.status_display;
        const suffix = document.createTextNode(` • ${notificacao.enviado_em}`);

        notificacaoMeta.append(prefix, strongDest, mid, badge, suffix);
        notificacaoMensagem.textContent = notificacao.mensagem;
        notificacaoSection.classList.remove("hidden");
    }

    function atualizarErros(erros) {
        if (!erros || erros.length === 0) {
            return;
        }

        errosTbody.replaceChildren();
        erros.forEach((erro) => {
            const tr = document.createElement("tr");

            const tdFila = document.createElement("td");
            const codeFila = document.createElement("code");
            codeFila.textContent = erro.fila;
            tdFila.appendChild(codeFila);

            const tdTentativa = document.createElement("td");
            tdTentativa.textContent = `#${erro.tentativa}`;

            const tdMsg = document.createElement("td");
            tdMsg.textContent = erro.mensagem;

            const tdData = document.createElement("td");
            tdData.textContent = erro.criado_em;

            tr.append(tdFila, tdTentativa, tdMsg, tdData);
            errosTbody.appendChild(tr);
        });

        errosSection.classList.remove("hidden");
    }

    function aplicarEstado(data) {
        if (statusBadge) {
            statusBadge.textContent = data.status_display;
            statusBadge.className = `badge badge-compra-${data.status.toLowerCase()}`;
        }

        if (liveUpdatedAt) {
            liveUpdatedAt.textContent = `Atualizado às ${data.atualizado_em}`;
        }

        atualizarStepper(data.status);
        atualizarAlerta(data);
        atualizarIngressos(data.ingressos);
        atualizarNotificacao(data.notificacao);
        atualizarErros(data.erros);

        if (data.finalizado) {
            finalizado = true;
            if (liveDot) {
                liveDot.classList.add("live-dot-done");
            }
            if (liveStatusText) {
                liveStatusText.textContent = "Processamento finalizado";
            }
            if (timerId !== null) {
                clearInterval(timerId);
                timerId = null;
            }
        }
    }

    async function consultarStatus() {
        try {
            const response = await fetch(statusUrl, { cache: "no-store" });
            if (!response.ok) {
                return;
            }
            const data = await response.json();
            aplicarEstado(data);
        } catch (_err) {
            // Mantém polling ativo em falhas transitórias de rede
        }
    }

    if (!finalizado) {
        consultarStatus();
        timerId = setInterval(consultarStatus, 2000);
    }
});

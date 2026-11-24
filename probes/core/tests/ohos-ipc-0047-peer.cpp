#include <LibCore/EventLoop.h>
#include <LibIPC/TransportSocket.h>
#include <sys/socket.h>
#include <sys/wait.h>
#include <unistd.h>

int main()
{
    int sockets[2];
    VERIFY(socketpair(AF_UNIX, SOCK_STREAM, 0, sockets) == 0);
    auto child = fork();
    VERIFY(child >= 0);
    if (child == 0) {
        close(sockets[0]);
        VERIFY(dup2(sockets[1], STDIN_FILENO) == STDIN_FILENO);
        close(sockets[1]);
        VERIFY(setgid(21002) == 0 && setuid(21002) == 0);
        execl("/ipc-tests", "ipc-tests", "--ignored", "--exact", "transport_socket::tests::echo_cpp_peer_on_stdin", nullptr);
        _exit(1);
    }
    close(sockets[1]);
    VERIFY(setgid(21001) == 0 && setuid(21001) == 0);
    Core::EventLoop loop;
    auto transport = MUST(IPC::TransportSocket::adopt_fd(sockets[0]));
    size_t const sizes[] { 65535, 65536, 65537, 76125, 1048576, 1 };
    for (size_t index = 0; index < 6; ++index) {
        IPC::MessageDataType bytes;
        for (size_t offset = 0; offset < sizes[index]; ++offset)
            bytes.append(static_cast<u8>(index + offset));
        int pipe_fds[2];
        VERIFY(pipe(pipe_fds) == 0);
        u8 marker = index;
        VERIFY(write(pipe_fds[1], &marker, 1) == 1);
        close(pipe_fds[1]);
        Vector<IPC::Attachment> attachments;
        attachments.append(IPC::Attachment::from_fd(pipe_fds[0]));
        MUST(transport->post_message(move(bytes), attachments));
    }
    size_t received = 0;
    while (received < 6) {
        transport->wait_until_readable();
        auto shutdown = transport->read_as_many_messages_as_possible_without_blocking([&](auto&& message) {
            VERIFY(received < 6 && message.bytes.bytes().size() == sizes[received]);
            for (size_t offset = 0; offset < sizes[received]; ++offset)
                VERIFY(message.bytes.bytes()[offset] == static_cast<u8>(~(received + offset)));
            VERIFY(message.attachments.size() == 1);
            u8 marker = 0xff;
            VERIFY(read(message.attachments.dequeue().fd(), &marker, 1) == 1 && marker == received);
            ++received;
        });
        VERIFY(shutdown == IPC::TransportSocket::ShouldShutdown::No || received == 6);
    }
    int status;
    VERIFY(waitpid(child, &status, 0) == child && WIFEXITED(status) && WEXITSTATUS(status) == 0);
    return 0;
}
